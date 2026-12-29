"""Names from the selected game build, indexed by game IDs (never file order)."""
import json
import re
import struct
import warnings
from functools import lru_cache
from collections import Counter, defaultdict
from chibi_names import collect as chibi_models

from inventory import ROOT
from story_index import _RICH_TEXT, _data, _rows, _script_files, _words


_CHARACTER = re.compile(r'^comchar/.*/char/(hero|monster|npc)/(\d+)\.ys$')
_CJK = re.compile(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]')
_TOKEN = re.compile(r'[a-fA-F0-9]{32}')
_KINDS = ('heroes', 'enemies', 'npcs', 'weapons', 'skins', 'skills', 'functors', 'sigils',
          'chapters', 'stickers', 'stories')

# Descriptive labels for identified non-character prefabs. They never assign
# an owner, and an updated bundle cannot silently inherit an old description.
_CHIBI_REFERENCES = {
    ('10027', 'bc7b40f709b8b750de2e552b7f24b1e0'): 'Mannequin · Silhouette',
    ('6000', 'ed156523a7cf476b9025a3f8bfb72415'): 'Robot · War Chess',
    ('6001', 'd49396d2c1c86bf3eb9b1b18ead2d93d'): 'Cat on a robot · Green cap',
    ('6101', 'a36f5572570076ad4d1310a1f884e801'): 'Quiz mascot · Dog',
    ('fx_6000', '1b71caa468987f8132e9c85dc5390654'): 'Robot · Scene effect',
    ('fx_9049_zhanqi_yb', '95ea1dfe14665bc561b5443b0823c4dc'): 'Chessboard effect · 9049',
    ('props_pillow_zuma', 'ef7d2f330a16a8553ededbe9269192bc'): 'Pillow · Zuma',
    ('qw_dove', 'd678d897e7882d1dad880ee61cbf6341'): 'Dove',
    ('qw_graypeople', '24cabf0b8cc991027bce4a0f6f389f0a'): 'Gray silhouette',
    ('snowman_blue', 'f721b85b7194410e27af0f220d590eb6'): 'Blue snowman',
    ('snowman_red', 'fcdb8be4275bf1ce0eb85ce9ffd8ec92'): 'Red snowman',
    ('yingzi', '5bfc6c262af19c800d8c298b3c87ebce'): 'Shadow',
}

# The Global QW prefabs below reference the named actor's exact CAB in their
# external dependency tables. Shared-role NPCs deliberately have no alias.
_CHIBI_MODELS = {
    '7ff0f352dc3dd37034464e0a3f152b25': ('qw_monster_2937', '2937'),
    '39407deb1ff2525ec9b70f78f6de3511': ('qw_monster_3919', '3919'),
    '02d5737f3a02b88c2b038c1425bb4bce': ('qw_npc_9508_1', '9508'),
}


def _text(value):
    if not isinstance(value, str):
        return ''
    return _RICH_TEXT.sub('', value).strip()


def _english(value):
    return bool(re.search('[a-zA-Z]', value)) and not _CJK.search(value) and not _TOKEN.search(value)


def _table(files, table):
    if f'config/{table}.lua.bytes' not in files:
        return
    try:
        yield from _rows(files, table)
    except (ValueError, KeyError, TypeError, IndexError, struct.error) as exc:
        warnings.warn(f'Cannot read {table} names: {exc}', RuntimeWarning)


@lru_cache(maxsize=2)
def _script_labels(path, stamp):
    """Keep only labels between refreshes, releasing the large Unity script bundle."""
    files = _script_files(path)
    names = {kind: {} for kind in _KINDS}
    for row in _table(files, 'herocfg'):
        code = str(row['id'])
        person = _text(row.get('suffix'))
        form = _text(row.get('name'))
        # Administrator has a localization placeholder in the modifier-name field.
        if code == '1001' or form == person:
            form = ''
        if person or form:
            names['heroes'][code] = ' · '.join(filter(None, (person, form)))
        if weapon := _text(row.get('weapon_name')):
            names['weapons'][code] = weapon

    tables = (
        ('skincfg', 'skins', 'name'), ('heroskillcfg', 'skills', 'name'),
        ('equipsuitcfg', 'sigils', 'name'), ('storycfg', 'stories', 'name'),
        ('chaptercfg', 'chapters', 'subhead'), ('chapterclientcfg', 'chapters', 'name'),
        ('chatstickercfg', 'stickers', 'name'), ('monstercfg', 'enemies', 'name'),
    )
    for table, kind, field in tables:
        for row in _table(files, table):
            code = _text(row.get('icon')).lower() if kind == 'stickers' else str(row['id'])
            if code and (name := _text(row.get(field))):
                names[kind][code] = name

    # WeaponServantCfg stores effect data. Its display names live in the ItemCfg parts.
    servants = {row['id'] for row in _table(files, 'weaponservantcfg')}
    for filename in files:
        if match := re.fullmatch(r'config/(itemcfg\d*)\.lua\.bytes', filename):
            for row in _table(files, match[1]):
                if row['id'] in servants and (name := _text(row.get('name'))):
                    names['functors'][str(row['id'])] = name
    names['chibi'] = chibi_models(files)
    names['actors'] = {str(r['id']): match[1] for r in _words(files)
                       if (match := re.fullmatch(r'(1\d{4}|6\d{3})ui_story', r.get('prefab_name') or ''))}
    return names


def _translations(inv):
    """Match readable JSON translation packs by identical localization keys only."""
    zh_key = inv.paths.get('i18ntranslate/translate/zh_cn.ys')
    en_key = inv.paths.get('i18ntranslate/translate/en.ys')
    if not zh_key or not en_key:
        return {}
    if 'i18ntranslate/fileiddata.ys' in inv.paths:
        # A text key is scoped to its exact occurrence. Never use translated
        # display strings as lookup keys for the indexed translation packs.
        return {}
    from models import Library
    from story_index import _bytes

    lib = Library(inv)

    def entries(data, path=()):
        if isinstance(data, str):
            yield path, data
        elif isinstance(data, (list, dict)):
            for key, value in (data.items() if isinstance(data, dict) else enumerate(data)):
                yield from entries(value, path + (key,))

    def strings(key):
        assets = [ref for ref in lib.bundle(key).container.values() if ref.deref().type.name == 'TextAsset']
        for ref in assets:
            raw = _bytes(ref)
            if not raw.removeprefix(b'\xef\xbb\xbf').lstrip().startswith((b'{', b'[')):
                continue
            # Indices can start over in each named table.
            prefix = (ref.deref().peek_name(),) if len(assets) > 1 else ()
            yield from entries(json.loads(raw), prefix)

    english = dict(strings(en_key))
    result = {}
    for code, source in strings(zh_key):
        original, translated = _text(source), _text(english.get(code))
        if original and _english(translated):
            # A shared Chinese string can have several context-dependent translations.
            if result.setdefault(original, translated) != translated:
                result[original] = ''
    return result


def game_names(inv):
    if hasattr(inv, '_game_names'):
        return inv._game_names
    local = {kind: {} for kind in _KINDS}
    originals = {kind: {} for kind in _KINDS}
    local['originals'] = originals
    local.update(chibi={}, modelNames={}, nameNotes={})
    chibi, actors = {}, {}
    key = inv.paths.get('scripts64') or inv.paths.get('scripts32')
    if key:
        try:
            labels = _script_labels(inv.asset_path(key), tuple(inv.entries[key]['stamp']))
            for kind, values in labels.items():
                if kind == 'chibi':
                    chibi = values
                    continue
                if kind == 'actors':
                    actors = values
                    continue
                originals[kind].update(values)
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error) as exc:
            warnings.warn(f'Cannot read game names: {exc}', RuntimeWarning)

    tips = _data(inv)[2]
    reference = ROOT / 'data/heroes.json'
    heroes = json.loads(reference.read_bytes()) if reference.is_file() else {}
    for path in inv.paths:
        match = _CHARACTER.match(path)
        if not match or match[2] not in tips:
            continue
        code = match[2]
        kind = {'hero': 'heroes', 'monster': 'enemies', 'npc': 'npcs'}[match[1]]
        zh, en = tips[code]
        if zh:
            originals[kind].setdefault(code, zh)
        if _english(en):
            # BattleTips gives the person, not their modifier form.
            if kind == 'heroes' and ' · ' in heroes.get(code, ''):
                en += ' · ' + heroes[code].split(' · ', 1)[1]
            local[kind][code] = en

    try:
        translations = _translations(inv)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error) as exc:
        warnings.warn(f'Cannot read optional translation packs: {exc}', RuntimeWarning)
        translations = {}
    en_text, zh_text = {}, {}
    if 'i18ntranslate/fileiddata.ys' in inv.paths:
        from game_text import load_text
        en_text, zh_text = load_text(inv, 'en'), load_text(inv, 'zh_cn')
    for kind, labels in originals.items():
        for code, original in list(labels.items()):
            parts = original.split(' · ') if kind == 'heroes' else [original]
            if any(_TOKEN.fullmatch(part) for part in parts):
                source = [_text(zh_text.get(p)) if _TOKEN.fullmatch(p) else p for p in parts]
                english = [_text(en_text.get(p)) if _TOKEN.fullmatch(p) else p for p in parts]
                if any(source):
                    labels[code] = ' · '.join(filter(None, source))
                else:
                    del labels[code]
                label = ' · '.join(dict.fromkeys(english)) if all(english) else ''
            else:
                label = ' · '.join(translations.get(part) or part for part in parts)
            if label and (_english(label) or kind in ('chapters', 'stickers', 'stories')):
                local[kind][code] = label
    if en_text:
        _model_names(inv, local, en_text, chibi, actors, zh_text)
    count = sum(bool(m and m[1]=='hero' and m[2] in local['heroes'])
                for m in (_CHARACTER.match(path) for path in inv.paths))
    local['source'] = (f'{count} in-game EN character names · reference fallback' if count else
                       'Reference names' if not any(originals.values()) else 'Game labels · reference names')
    inv._game_names = local
    return local


def _model_names(inv, local, en, chibi, actors, zh):
    from story_index import _archive
    from game_text import resolve_text

    def label(key):
        value = _text(resolve_text(key, en))
        return value if _english(value) and value.lower() not in ('pending', 'null', 'none') else ''

    for code, (keys, owner) in chibi.items():
        names = {label(k) for k in (keys if isinstance(keys, tuple) else (keys,))}
        if owner or (len(names) == 1 and '' not in names):
            local['chibi'][code] = (next(iter(names), ''), owner)
        elif len(names - {''}) >= 2:
            # A single QW world prefab plays multiple roles. Show a selection
            # of its actual role names and explicitly mark the model as shared.
            roles = sorted(names - {''})
            local['modelNames'][code] = ' / '.join(roles[:2])
            local['nameNotes'][code] = f'Shared NPC model · {len(roles)} roles'
    if getattr(inv, 'region', '') == 'global':
        for path, key in inv.paths.items():
            if not path.startswith('comcharq/') or '/assets/' in path:
                continue
            stem = path.rsplit('/', 1)[-1].removesuffix('.ys').removesuffix('_tpose')
            alias = _CHIBI_MODELS.get(key)
            if alias and stem == alias[0] and alias[1] in local['chibi']:
                code = stem.removeprefix('qw_npc_')
                local['modelNames'][code] = local['chibi'][alias[1]][0]
                local['nameNotes'][code] = 'Reference label · linked model ' + alias[1]
            title = _CHIBI_REFERENCES.get((stem, key))
            if title and stem not in local['chibi']:
                local['modelNames'][stem] = title
                local['nameNotes'][stem] = 'Reference label · matched to the Global prefab'
    index = _archive(inv)
    speakers = index.get('speakers', {})
    counts, direct = defaultdict(Counter), defaultdict(Counter)
    native = {}
    for scene in index.get('cues', {}).values():
        for line, cue in scene.items():
            sprite = cue.get('sprite', '')
            actor = actors.get(str(line))
            if not actor and not re.fullmatch(r'story_(?:1\d{4}|6\d{3})', sprite):
                continue
            token = speakers.get(cue.get('name'))
            name = label(token)
            if name and len(name) <= 64 and name not in ('Me', 'Admin', 'Unknown'):
                # Sprite commands can also affect the previous speaker during
                # transitions. Prefer the dialogue row's own prefab when set.
                code = actor or sprite[6:]
                (direct if actor else counts)[code][name] += 1
                native[code, name] = _text(resolve_text(token, zh))
    for code, token in getattr(inv, '_character_labels', {}).items():
        if name := label(token):
            local['modelNames'][code] = name
            local['nameNotes'][code] = 'Character parameters'
    roles = {match[2]: match[1] for path in inv.paths if (match := _CHARACTER.match(path))}
    for path in inv.paths:
        # Some NPC prefabs bind to an existing hero's rig (e.g. 10124, 10125).
        if match := re.fullmatch(r'comchar/char/(1\d{4})(?:ui)?_(?:story|tpose)\.ys', path):
            roles.setdefault(match[1], 'npc')
    for code, role in roles.items():
        if role == 'npc' or (role == 'hero' and code.startswith('6')):
            # Skin IDs must be exact; never truncate a five-digit NPC code.
            if skin := local['skins'].get(code):
                local['modelNames'][code] = skin
                local['nameNotes'][code] = 'Skin table'
            elif code not in local['modelNames'] and (direct[code] or counts[code]):
                matches = direct[code] or counts[code]
                name, hits = matches.most_common(1)[0]
                if (hits >= 3 and hits >= 0.75 * matches.total()) or (direct[code] and len(matches) == 1):
                    local['modelNames'][code] = name
                    local['nameNotes'][code] = f'Inferred from dialogue · {hits} matching ' + ('lines' if hits > 1 else 'line')
                    if role == 'npc':
                        local['npcs'][code] = name
                        local['originals']['npcs'][code] = native.get((code, name), '')
                elif direct[code] and hits >= 3 and role == 'npc':
                    roles_seen = [key for key, count in matches.most_common() if count >= 3]
                    if len(roles_seen) > 1:
                        local['modelNames'][code] = ' / '.join(roles_seen[:2])
                        local['nameNotes'][code] = f'Shared dialogue prefab · {len(roles_seen)} speaker labels'
