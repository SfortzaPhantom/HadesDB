"""Verify the first catalog variant of every hero outfit. No HTTP or PNG work."""
from collections import Counter, defaultdict
import gc
from itertools import groupby
import json
from pathlib import Path
import re
import struct
import sys
import time
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from catalog import catalog
from inventory import DEFAULT, Inventory
from models import Library, MeshHandler


IDLE = ('stand', 'ui_stand', 'idle', 'standby', 'idle01', 'stand01')
# 113701 and 1048 spell their body nodes "boby" and "bdoy" respectively.
# Both variants have the body01 material on the corresponding node.
REGIONS = {'face': r'face', 'hair': r'hair', 'eyes': r'eyes?|pupil', 'body': r'body|boby|bdoy'}


def verify(lib, key):
    # Observe the handler's *source* channels before geometry() expands an
    # implicit one-bone weight to the four weights expected by the renderer.
    observed = []
    process = MeshHandler.process

    def observe(handler):
        process(handler)
        observed.append(bool(handler.m_BoneIndices and not handler.m_BoneWeights))

    with patch.object(MeshHandler, 'process', observe):
        payload = lib.model(key)
    size, = struct.unpack_from('<I', payload)
    meta = json.loads(payload[4:4+size])
    blob = memoryview(payload)[4+size:]
    parts = meta['parts']
    nodes = meta['nodes']
    mats = meta['materials']
    visible = [p for p in parts if p['visible']]
    assert len(parts) == len(observed), 'geometry extraction failed for a part'
    assert visible and all(-1 <= n['parent'] < i for i, n in enumerate(nodes)), 'invalid hierarchy'
    stats = Counter(assembled=1, parts=len(parts), visible_parts=len(visible))
    issues = {}
    if meta['warnings']:
        issues['warnings'] = meta['warnings']
    if len(nodes) == 1 and not mats:
        issues['raw_mesh_fallback'] = True
    refs = {m['texture'] for m in mats if m['texture']}
    for ref in refs:
        lib.obj(ref, 'Texture2D')
    stats['textures'] = len(refs)
    bare = {mats[i]['name'] for p in visible for i in p['materials'] if not mats[i]['texture']}
    if bare:
        issues['untextured_visible_materials'] = sorted(bare)
    for label, prefix in REGIONS.items():
        matching = [p for p in visible if re.match(prefix, p['name'], re.I)]
        if any(mats[i]['texture'] for p in matching for i in p['materials']):
            stats[label] = 1
        else:
            issues['no_' + label] = [p['name'] for p in visible]

    def read(span, dtype='<f4'):
        start, length = span
        assert 0 <= start <= start + length * 4 <= len(blob)
        return np.frombuffer(blob, dtype=dtype, count=length, offset=start)

    for implicit, p in zip(observed, parts):
        attrs = p['attrs']
        assert len(read(attrs['position'])) == p['vertices'] * 3
        assert read(attrs['index'], '<u4').max() < p['vertices']
        if 'bones' not in p:
            stats['static_parts'] += 1
            if implicit or (p['visible'] and any(re.match(s, p['name'], re.I) for s in REGIONS.values())):
                issues.setdefault('unskinned_parts', []).append(p['name'])
            continue
        stats['skinned_parts'] += 1
        assert all(0 <= n < len(nodes) for n in p['bones'])
        joints = read(attrs['skinIndex'], '<u4')
        weights = read(attrs['skinWeight']).reshape(-1, 4)
        assert len(joints) == len(weights) * 4 == p['vertices'] * 4
        assert np.isfinite(weights).all() and joints.max() < len(p['bones'])
        if np.any(weights.sum(axis=1) < 1e-5):
            issues.setdefault('zero_weights', []).append(p['name'])
        if implicit:
            stats['implicit_rigid_parts'] += 1
            stats['implicit_rigid_models'] = 1
            assert (weights[:, 0] == 1).all() and (weights[:, 1:] == 0).all()

    options = meta['clips']
    stats['with_clips'] = int(bool(options))
    stats['clip_options'] = len(options)
    first = next((o for o in options if o['name'].lower() in IDLE), None)
    if first is None:
        issues['no_idle'] = [x['name'] for x in options[:4]]
    else:
        result = lib.animation(key, first['id'], True)
        assert result['tracks']
        moving = False
        for tr in result['tracks']:
            assert 0 <= tr['node'] < len(nodes)
            times = np.asarray(tr['times'])
            values = np.asarray(tr['values'])
            width = {'quaternion': 4, 'position': 3, 'scale': 3}.get(tr['property'], 1)
            assert len(values) == len(times) * width and np.isfinite(values).all()
            assert 0 <= times[0] <= times[-1] <= result['duration'] and (np.diff(times) > 0).all()
            if width > 1 and len(times) > 1 and np.any(np.ptp(values.reshape(-1, width),axis=0) > 1e-5):
                moving = True
        stats['idle_decoded'] = 1
        stats['idle_motion'] = int(moving)
        if not moving:
            issues['static_idle'] = first['path']
    return stats, issues


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    start = time.monotonic()
    inv = Inventory(sys.argv[1] if len(sys.argv) > 1 else DEFAULT)
    lib = Library(inv)
    sums = defaultdict(Counter)
    cases = defaultdict(list)
    heroes = [g for g in catalog(inv)['entries'] if g['kind'] == 'hero']
    for index, g in enumerate(heroes, 1):
        for outfit, variants in groupby(g['variants'], key=lambda v: v['outfit']):
            v = next(variants)
            bucket = 'alternate' if outfit else 'base'
            sums[bucket]['attempted'] += 1
            try:
                stats, issues = verify(lib, v['key'])
                sums[bucket].update(stats)
            except Exception as exc:
                issues = {'failure': f'{type(exc).__name__} {exc}'}
            for label, values in issues.items():
                cases[label].append(Path(v['path']).stem)
                print(label, v['path'], values, flush=True)
        lib.open.clear()
        lib.rigs.clear()
        gc.collect()
        if index % 20 == 0:
            print(f'Checked {index}/{len(heroes)} characters in {time.monotonic()-start:.1f}s', flush=True)
    sums['total'] = sums['base'] + sums['alternate']
    print(json.dumps(dict(build=inv.build, files=len(inv.entries), seconds=round(time.monotonic()-start,1),
                          counts=sums, cases=cases), ensure_ascii=False))
    return int(bool(cases.get('failure')) or not heroes)


if __name__ == '__main__':
    sys.exit(main())
