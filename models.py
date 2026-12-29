"""Assemble Unity prefabs from cached bundles without changing the source files."""
import gc
import json
import struct
import warnings
from collections import OrderedDict, defaultdict
from functools import lru_cache

import numpy as np
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler

import clips
import materials

# These bundles embed their own type trees, but store "0.0.0" as the editor version.
UnityPy.config.FALLBACK_UNITY_VERSION = '2022.3.21f1'
warnings.filterwarnings("ignore", message="No valid Unity version found.*")


def vec(v):
    return [v.x, v.y, v.z]


class Binary:
    """4-byte JSON length, space-padded metadata, aligned little-endian arrays."""
    def __init__(self):
        self.body = bytearray()

    def add(self, data, dtype='<f4'):
        array = np.asarray(data, dtype=dtype)
        index = [len(self.body), array.size]
        self.body.extend(array.tobytes())
        return index

    def pack(self, meta):
        header = json.dumps(meta, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
        header += b' ' * (-len(header) % 4)
        return struct.pack('<I', len(header)) + header + self.body


def geometry(buf, mesh, rig, weights, morphs=True, second_uv=False):
    data = MeshHandler(mesh)
    data.process()
    count = len(data.m_Vertices or [])
    if not count or not data.m_IndexBuffer:
        raise ValueError(f"{mesh.m_Name} — empty mesh")
    groups, indices = [], []
    for group, triangles in zip(mesh.m_SubMeshes, data.get_triangles()):
        group_indices = np.asarray(triangles, dtype=np.uint32).ravel() + (group.baseVertex or 0)
        groups.append(int(group_indices.size))
        indices.append(group_indices)
    indices = np.concatenate(indices)
    if not len(indices) or np.max(indices) >= count:
        raise ValueError(f"{mesh.m_Name} — invalid indices")
    attrs = dict(position=buf.add(data.m_Vertices), index=buf.add(indices, '<u4'))
    for attr, values, n in [('normal', data.m_Normals, 3), ('uv', data.m_UV0, 2)]:
        if values and len(values) == count:
            attrs[attr] = buf.add(np.asarray(values)[:, :n])
    if second_uv and data.m_UV1 and len(data.m_UV1) == count:
        attrs['uv1'] = buf.add(np.asarray(data.m_UV1)[:, :2])
    rigdata = {}
    if rig and data.m_BoneIndices and len(rig) == len(mesh.m_BindPose):
        # Rigidly skinned vertices omit the weight channel (one implicit weight of 1).
        joints = np.asarray(data.m_BoneIndices).reshape(count, -1)
        bone_weights = (np.asarray(data.m_BoneWeights).reshape(count, -1) if data.m_BoneWeights
                        else np.ones((count, 1)))
        if joints.max() < len(rig) and joints.shape[1] <= 4 and bone_weights.shape[1] <= 4:
            joints = np.pad(joints, ((0, 0), (0, 4-joints.shape[1])))
            bone_weights = np.pad(bone_weights, ((0, 0), (0, 4-bone_weights.shape[1])))
            attrs['skinIndex'] = buf.add(joints, '<u4')
            attrs['skinWeight'] = buf.add(bone_weights)
            rigdata = dict(bones=rig, bind=buf.add([[getattr(m, f'e{r}{c}') for c in range(4)
                                                    for r in range(4)] for m in mesh.m_BindPose]))
    shapes = []
    if morphs and mesh.m_Shapes:
        raw = mesh.m_Shapes
        for i, channel in enumerate(raw.channels):
            if not channel.frameCount:
                continue
            frame = raw.shapes[channel.frameIndex + channel.frameCount-1]
            verts = raw.vertices[frame.firstVertex:frame.firstVertex+frame.vertexCount]
            shapes.append(dict(name=channel.name, weight=weights[i]/100 if i < len(weights) else 0,
                               indices=buf.add([v.index for v in verts], '<u4'),
                               deltas=buf.add([vec(v.vertex) for v in verts])))
    return dict(attrs=attrs, groups=groups, shapes=shapes, vertices=count, **rigdata)


class Library:
    """UnityPy readers have shared cursors. The HTTP layer serializes reader access."""
    def __init__(self, inv):
        self.inv = inv
        self.open = OrderedDict()
        self.rigs = OrderedDict()

    def bundle(self, key):
        if key in self.open:
            self.open.move_to_end(key)
            return self.open[key]
        path = self.inv.file(key)
        entry = self.inv.entries[key]
        if not entry['complete']:
            raise ValueError("Incomplete file")
        def size(k):
            return self.inv.entries[k]['stamp'][0]
        evicted = False
        while self.open and (len(self.open) >= 48 or sum(map(size, self.open)) + size(key) > 180 << 20):
            self.open.popitem(last=False)
            evicted = True
        if evicted and size(key) > 1 << 20:
            gc.collect()
        with path.open('rb') as f:
            f.seek(entry['offset'])
            env = UnityPy.load(f.read())
        file = next(iter(env.assets), None)
        if file is None:
            raise ValueError("Empty UnityFS")
        self.open[key] = file
        return file

    def ref(self, ptr):
        if not ptr or not ptr.assetsfile:
            return None
        src = ptr.assetsfile
        if ptr.m_FileID:
            if not 0 < ptr.m_FileID <= len(src.externals):
                return None
            name = src.externals[ptr.m_FileID-1].path.split('/')[-1]
        else:
            name = src.name
        key = self.inv.cabs.get(name)
        return f'{key}/{ptr.m_PathID}' if key else None

    def obj(self, ref, expected):
        key, num = ref.split('/')
        obj = self.bundle(key).objects[int(num)]
        if obj.type.name != expected:
            raise ValueError(f"Expected {expected}")
        return obj

    @lru_cache(maxsize=24)
    def texture(self, ref, size=2048):
        return materials.encode(self.obj(ref, "Texture2D"), size)

    def contents(self, key):
        file = self.bundle(key)
        return [dict(id=str(o.path_id), type=o.type.name, name=o.peek_name() or o.type.name,
                     path=file.container.path_dict.get(o.path_id, ""), size=o.byte_size)
                for o in file.objects.values() if o.type.name in
                ('Mesh', 'Texture2D', 'AnimationClip', 'Material', 'Avatar', 'AnimatorController')]

    def animation(self, key, ref, stationary):
        if key not in self.rigs:
            self.model(key)
        paths, shapes, allowed = self.rigs[key]
        if ref not in allowed:
            raise ValueError("This clip is not linked to this model")
        obj = self.obj(ref, "AnimationClip")
        result = clips.decode(obj, paths, shapes)
        if not result['tracks']:
            raise ValueError("No tracks for this skeleton")
        if stationary:
            roots = {idx for path, idx in paths.items() if path.split('/')[-1].lower() == 'root'}
            for tr in result['tracks']:
                if tr['property'] == 'position' and tr['node'] in roots:
                    values = tr['values']
                    for i in (0, 2):
                        values[i::3] = [values[i]] * (len(values)//3)
        return result

    def raw(self, key, num):
        obj = self.obj(f"{key}/{num}", 'Mesh')
        buf = Binary()
        mesh = obj.read()
        geo = geometry(buf, mesh, [], [])
        node = dict(name=mesh.m_Name, parent=-1, position=[0,0,0], rotation=[0,0,0,1], scale=[1,1,1])
        part = dict(name=mesh.m_Name, node=0, materials=[], visible=True, **geo)
        meshes = [dict(id=str(o.path_id),name=o.peek_name() or str(o.path_id))
                  for o in obj.assets_file.objects.values() if o.type.name == 'Mesh']
        return buf.pack(dict(nodes=[node], parts=[part], materials=[], clips=[], warnings=[],
                             meshList=meshes, meshId=str(num)))

    def model(self, key, preview=False):
        file = self.bundle(key)
        chibi = self.inv.names.get(key, '').startswith('comcharq/')
        bytype = defaultdict(list)
        for obj in file.objects.values():
            bytype[obj.type.name].append(obj)
        # A bundle may include FBX imports and animation source skeletons alongside a prefab.
        prefabs = {ptr.m_PathID for name, ptr in file.container.items()
                   if name.lower().endswith('.prefab') and not ptr.m_FileID}
        transforms = {obj.path_id:obj.read() for obj in bytype['Transform']}
        roots = [i for i,t in transforms.items() if t.m_GameObject.m_PathID in prefabs]
        if not roots:
            roots = [i for i,t in transforms.items() if not t.m_Father]
        nodes, node_for, objects, paths, errors = [], {}, {}, {}, []
        def visit(tid, parent, path):
            if tid in node_for or tid not in transforms:
                return
            t = transforms[tid]
            go = t.m_GameObject.read()
            idx = len(nodes)
            objects[t.m_GameObject.m_PathID] = idx
            node_for[tid] = idx
            if parent != -1:
                path = (path+'/' if path else '') + go.m_Name
            paths.setdefault(path, idx)
            nodes.append(dict(name=go.m_Name, parent=parent, position=vec(t.m_LocalPosition),
                              rotation=vec(t.m_LocalRotation)+[t.m_LocalRotation.w],
                              scale=vec(t.m_LocalScale), active=bool(go.m_IsActive)
                              and (parent < 0 or nodes[parent]['active'])))
            for child in t.m_Children:
                visit(child.m_PathID, idx, path)
        for tid in roots:
            visit(tid, -1, '')
        # A few chibi prefabs retain placement from the game scene, including a
        # sideways yaw. Keep local bone transforms and animation paths intact.
        if chibi and len(roots) == 1 and nodes:
            nodes[0].update(position=[0, 0, 0], rotation=[0, 0, 0, 1])
        filters = {f.m_GameObject.m_PathID:f.m_Mesh for f in (x.read() for x in bytype['MeshFilter'])}
        buf, parts, mats, mat_indices, shapes = Binary(), [], [], {}, {}
        sources = {key: file}
        clip_ids = {}
        def material(ptr):
            ref = self.ref(ptr)
            if ref not in mat_indices:
                desc = None
                if ref:
                    try:
                        desc = materials.describe(self.obj(ref, 'Material'), self.ref)
                    except (KeyError, ValueError):
                        errors.append('Missing material ' + ref)
                if desc is None:
                    desc = dict(name='No material', maps=[], texture=None, color='#b6bed0')
                if not chibi:
                    desc.pop('secondLayer', None)
                mat_indices[ref] = len(mats)
                mats.append(desc)
            return mat_indices[ref]
        for cls in ('SkinnedMeshRenderer','MeshRenderer'):
            for obj in bytype[cls]:
                r = obj.read()
                go = r.m_GameObject.m_PathID
                idx = objects.get(go)
                if idx is None:
                    continue
                node = nodes[idx]
                skinned = cls == 'SkinnedMeshRenderer'
                ptr = r.m_Mesh if skinned else filters.get(go)
                ref = self.ref(ptr)
                if not ref:
                    if ptr:
                        errors.append(f"{node['name']} — missing mesh bundle")
                    continue
                try:
                    reader = self.obj(ref, 'Mesh')
                    sources[ref.split('/')[0]] = reader.assets_file
                    rig = [node_for.get(b.m_PathID, idx) for b in r.m_Bones] if skinned else []
                    weights = r.m_BlendShapeWeights or [] if skinned else []
                    material_ids = [material(m) for m in r.m_Materials]
                    second_uv = any(mats[m].get('secondLayer') for m in material_ids)
                    geo = geometry(buf, reader.read(), rig, weights, not preview, second_uv)
                    shapes[idx] = [s['name'] for s in geo['shapes']]
                    parts.append(dict(name=node['name'], node=idx, visible=bool(r.m_Enabled and node['active']),
                                      materials=material_ids, **geo))
                except Exception as exc:
                    errors.append(f"{node['name']} — {exc}")
        if not parts:
            if bytype['Mesh']:
                order = sorted(bytype['Mesh'], key=lambda x:'_EffectMesh' not in (x.peek_name() or ''))
                for obj in order[:10]:
                    try:
                        return self.raw(key, obj.path_id)
                    except ValueError:
                        continue
            raise ValueError('No meshes in local bundles. ' + ' '.join(errors[:2]))
        if not any(p['visible'] for p in parts):
            for part in parts:
                part['visible'] = True
        if not preview:
            for obj in bytype['Animator']:
                animator = obj.read()
                if animator.m_GameObject.m_PathID not in objects:
                    continue
                controller = self.ref(animator.m_Controller)
                if not controller:
                    continue
                try:
                    ctrl = self.obj(controller, 'AnimatorController').read()
                    for ptr in ctrl.m_AnimationClips:
                        if ref := self.ref(ptr):
                            clip_ids[ref] = True
                except (KeyError, ValueError, AttributeError):
                    continue
            for src, bundle in sources.items():
                for obj in bundle.objects.values():
                    if obj.type.name == "AnimationClip":
                        clip_ids.setdefault(f"{src}/{obj.path_id}", False)
        options = []
        for ref, linked in clip_ids.items():
            try:
                src = ref.split('/')[0]
                if src not in sources and self.inv.entries[src]['counts'].get('74') == 1:
                    path = self.inv.names.get(src, src)
                    options.append(dict(id=ref, name=path.rsplit('/',1)[-1].split('@')[-1].split('.')[0],
                                        path=path, linked=linked))
                    continue
                obj = self.obj(ref, 'AnimationClip')
                options.append(dict(id=ref, name=obj.peek_name() or "Clip",
                                    path=obj.assets_file.container.path_dict.get(obj.path_id, ""), linked=linked))
            except (KeyError, ValueError):
                continue
        def order(opt):
            low = opt['name'].lower()
            idle = low in ('stand','ui_stand','idle','standby','idle01','stand01')
            return (not (idle and opt['linked']), not idle, 'display/' in opt['path'], not opt['linked'], low)
        options.sort(key=order)
        if not preview:
            self.rigs[key] = paths, shapes, set(clip_ids)
            self.rigs.move_to_end(key)
            if len(self.rigs) > 10:
                self.rigs.popitem(last=False)
        return buf.pack(dict(nodes=nodes, parts=parts, materials=mats, clips=options, warnings=errors))
