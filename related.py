"""Join locally available character resources by manifest IDs and timeline records."""
from io import BytesIO
from pathlib import PurePosixPath
import re


# The 6xxx namespace includes unrelated actors and monsters. These aliases have
# explicit links from the corresponding prefab to 9084/9049 dorm assets.
_CHIBI_ALIASES = {'1084': '6084', '1049': '6112'}
_PARTS = ('skills', 'art', 'weapon', 'chibi', 'battle', 'fx', 'other')
_CORE_SUFFIXES = ('101', '201', '202', '203', '209', '305')


def _code(value):
    value = str(value)
    if not re.fullmatch(r'[0-9]{4,6}', value):
        raise ValueError('Expected a numeric character ID')
    return value


def _group(path, code):
    if path == f'atlas/{code}.ys' or path == f'combattle/atlas/skill_{code}.ys':
        return 'skills'
    if path.startswith('comcharq/'):
        return 'chibi'
    if path.startswith('combattle/'):
        return 'battle'
    if path.startswith('comeffect/') or '/comeffect/' in path:
        return 'fx'
    if '/weapon/' in path or path.startswith('comchar/weapontimeline/'):
        return 'weapon'
    if '/char/' in path or path.startswith(('atlas/', 'assets/uiresources/')):
        return 'art'
    return 'other'


def _title(p, group, code):
    if group == 'skills':
        return 'Skill icons' if p.startswith('atlas/') else 'Combat icons'
    if p == f'combattle/timeline/{code}_timeline.ys':
        return 'Combat actions'
    if p == f'combattle/ui/rolebattlepanel/{code}.ys':
        return 'Battle HUD'
    if p.startswith('comchar/assets/') and re.search(r'/char/(hero|monster|npc)/', p):
        return 'Models, materials and motion'
    path = PurePosixPath(p)
    if p.startswith('comchar/weapon/'):
        return 'Weapon · ' + path.stem.split('ui_')[0]
    return f'{path.parent.name} · {path.stem}'


def related(inv, code):
    """Character-level links, including shared effects and alternate outfits.

    Limit numeric matching to character-specific paths. Buff IDs and unrelated
    6xxx NPCs may coincide with a hero code. Never treat these as global IDs.
    """
    code = _code(code)
    chibi = [code]
    if len(code) == 4 and code.startswith('1'):
        chibi.append('9' + code[1:])
        if code in _CHIBI_ALIASES:
            chibi.append(_CHIBI_ALIASES[code])
    suffix = r'(?:[0-9]{2})?(?![0-9])' if len(code) == 4 else r'(?![0-9])'
    normal = re.compile(r'(?<![0-9])' + code + suffix)
    mini = re.compile(r'(?<![0-9])(?:' + '|'.join(chibi) + ')' + suffix)
    records = []
    for path, key in inv.paths.items():
        if not path.startswith(('comchar/', 'comcharq/', 'comeffect/', 'combattle/',
                                'atlas/', 'assets/uiresources/ui_art/system/')):
            continue
        if path.startswith('comchar/char/'):
            continue
        pattern = mini if path.startswith('comcharq/') else normal
        if not pattern.search(path):
            continue
        entry = inv.entries[key]
        if not entry.get('complete'):
            continue
        counts = entry['counts']
        group = _group(path, code)
        records.append(dict(key=key, path=path, group=group, title=_title(path, group, code),
                            textures=counts.get('28', 0), meshes=counts.get('43', 0),
                            clips=counts.get('74', 0)))
    records.sort(key=lambda r: (_PARTS.index(r['group']), r['path'].count('/'), r['path']))
    return records


def _objects(lib, path, cls):
    key = lib.inv.paths.get(path)
    if key and lib.inv.entries[key].get('complete'):
        for obj in lib.bundle(key).objects.values():
            if obj.type.name == cls:
                yield key, obj


def icons(lib, code):
    """Use only the timeline row matching a sprite's exact numeric name.

    Actions with multiple clips are represented by their first animation and
    full timeline duration. Many cosmetic or context icons have no action.
    """
    code = _code(code)
    timeline = {}
    for _, obj in _objects(lib, f'combattle/timeline/{code}_timeline.ys', 'MonoBehaviour'):
        row = obj.read_typetree()
        if 'ID' not in row or 'duration' not in row:
            continue
        clips = [c for c in row.get('clips', []) if c.get('clip')]
        first = min(clips, key=lambda c: c.get('begin', 0)) if clips else {}
        # Battle actions store normalized event starts. The action length and the
        # animation length can differ, especially for multi-stage attacks.
        duration = float(row['duration'])
        events = []
        for field, event in (('clips','animation'),('hitEffects','hit'),('effects','fx'),('cameras','camera')):
            for entry in row.get(field) or ():
                time = float(entry.get('begin') or 0) * duration
                label = (entry.get('clip') or entry.get('effectPath') or entry.get('cameraPath') or '')
                events.append(dict(time=round(time,4),kind=event,name=label.split('/')[-1]))
        timeline[str(row['ID'])] = dict(clip=first.get('clip'), duration=duration,
                                         frames=round(row.get('frameCount') or 0),
                                         events=sorted(events,key=lambda e:e['time']))
    items = []
    for group, path in [('skills', f'atlas/{code}.ys'), ('battle', f'combattle/atlas/skill_{code}.ys')]:
        for key, obj in _objects(lib, path, 'Sprite'):
            name = obj.peek_name() or ''
            action = timeline.get(name, dict(clip=None,duration=None,frames=0,events=[]))
            items.append(dict(id=f'{key}/{obj.path_id}', name=name, group=group, **action))
    order = {code + suffix: i for i, suffix in enumerate(_CORE_SUFFIXES)}
    items.sort(key=lambda i: (i['group'] != 'skills', order.get(i['name'], len(order)), i['name']))
    return items


def icon_png(lib, ref):
    """UnityPy handles atlas packing rotation, trimming and alpha splitting."""
    sprite = lib.obj(ref, 'Sprite').read()
    result = BytesIO()
    sprite.image.save(result, format='PNG', compress_level=2)
    return result.getvalue()
