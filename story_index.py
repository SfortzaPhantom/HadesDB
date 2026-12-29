"""Join locally installed story art, cutscenes and BattleTips without unpacking to disk."""
from __future__ import annotations

import json
import re
import struct
import warnings
from tempfile import NamedTemporaryFile
from collections import defaultdict
from pathlib import Path, PurePosixPath
from threading import RLock

from game_text import load_text, resolve_text


_BG = 'comsingle/textureconfig/background/'
_CG_SMALL = 'comsingle/textureconfig/illustratedhandbook/collect_s/'
_LOADING = 'comsingle/textureconfig/loading/'
_PORTRAIT = 'comsingle/textureconfig/story/character/'
_EXPRESSION = 'textureconfig/story/storyexpression/'
_PLOT = 'textureconfig/illustratedhandbook/itemplot_'
_TIMELINE = 'comeffect/storytimeline/map/'
_VIDEO = 'SofdecAsset/story/'
_PLOT_PATH = re.compile(r'^Map/Plot(?:Normal|Hard)/Chapter(\d+)/', re.I)
_ACTIVITY_PATH = re.compile(r'^Map/Activity/Activity(\d+)/', re.I)
_STAGE_ID = re.compile(r'(?:101|102|103|104|111|113|121|123|131|133)(\d{2})\d{2}')
_RICH_TEXT = re.compile(r'</?(?:color|size|b|i|material|quad|sprite)(?:[ =][^>]*)?>', re.I)
_HERO_PATH = re.compile(r'^comchar/assets/comchar/artresources/char/hero/(1\d{3})\.ys$')
_STORY_FILE = Path(__file__).parent / 'data' / 'story_assets.json'
_STORY_SCHEMA = 7
_WORD_LOCK = RLock()


def _varint(raw, pos):
    value = 0
    for shift in range(0, 70, 7):
        if pos >= len(raw):
            raise ValueError('Truncated protobuf integer')
        byte = raw[pos]
        pos += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, pos
    raise ValueError('Overlong protobuf integer')


def _columns(raw):
    """Scalar fields of SceneMap and BattleTips. Nested fields stay as raw bytes."""
    pos = 0
    while pos < len(raw):
        tag, pos = _varint(raw, pos)
        field, kind = divmod(tag, 8)
        if not field or kind not in (0, 1, 2, 5):
            raise ValueError('Unsupported protobuf field')
        if kind == 0:
            value, pos = _varint(raw, pos)
        else:
            if kind == 2:
                size, pos = _varint(raw, pos)
            else:
                size = 8 if kind == 1 else 4
            if pos + size > len(raw):
                raise ValueError('Truncated protobuf field')
            value = raw[pos:pos + size]
            pos += size
        yield field, value


def lua_constants(raw, *, cues=None):
    """Read literal tables and strings from stripped little-endian LuaJIT 2 dumps.

    Only the constant sections are read. No game code is executed.
    """
    if not raw.startswith(b'\x1bLJ\x02'):
        raise ValueError('Unexpected Lua format')
    pos = 4

    def integer():
        nonlocal pos
        value, pos = _varint(raw, pos)
        return value

    def string(size):
        nonlocal pos
        pos += size
        if pos > end:
            raise ValueError('Truncated Lua string')
        return raw[pos-size:pos].decode('utf-8', 'replace')

    def atom():
        kind = integer()
        if kind >= 5:
            return string(kind-5)
        if kind == 3:
            n = integer()
            return n - 2**32 if n >= 2**31 else n
        if kind == 4:
            return struct.unpack('<d', struct.pack('<II', integer(), integer()))[0]
        return (None, False, True)[kind]

    flags = integer()
    if flags & 3 != 2:
        raise ValueError('Expected stripped little-endian LuaJIT')
    while (length := integer()):
        end = pos+length
        if end > len(raw) or length < 7:
            raise ValueError('Truncated Lua constants')
        upvalues = raw[pos+3]
        pos += 4
        count = integer()
        nnumber = integer()
        ncode = integer()
        start = pos
        pos += 4*ncode + 2*upvalues
        constants = [] if cues is not None else None
        for _ in range(count):
            kind = integer()
            literal = None
            if kind >= 5:
                literal = string(kind-5)
                yield literal
            elif kind == 1:
                array_size, hash_size = integer(), integer()
                table = {i: atom() for i in range(array_size)}
                for _ in range(hash_size):
                    key = atom()
                    table[key] = atom()
                yield table
            elif kind:
                for _ in range(4 if kind == 4 else 2):
                    integer()
            if constants is not None:
                # A child prototype also takes a slot. Offsets in literal references
                # count backwards from the last slot of this particular prototype.
                constants.append(literal)
        if constants and 'GetWordFromCfg' in constants:
            numbers = []
            for _ in range(nnumber):
                number = integer()
                if number & 1:
                    integer()  # Duration and movement constants are doubles.
                else:
                    numbers.append(number >> 1)
            constants.reverse()
            cues.append((numbers, constants, _name_reference(raw[start:start+4*ncode], constants)))
        if pos > end:
            raise ValueError('Truncated Lua prototype')
        pos = end


def _name_reference(code, literals):
    """Recognize only literal StoryNameCfg[N].name lookups. No instructions run."""
    if 'StoryNameCfg' not in literals or 'leftNameTxt_' not in literals:
        return None
    names = set()
    pos = code.find(b'\x36')  # LuaJIT 2.1 GGET
    while 0 <= pos <= len(code)-12:
        offset = pos
        pos = code.find(b'\x36', pos+1)
        if offset % 4:
            continue
        _, target, slot = struct.unpack_from('<BBH', code, offset)
        if slot >= len(literals) or literals[slot] != 'StoryNameCfg':
            continue
        op, out, number, src = code[offset+4:offset+8]
        if op == 41 and offset+16 <= len(code):  # KSHORT + TGETV for a larger literal.
            if code[offset+8:offset+12] != bytes((56, target, out, target)):
                continue
            number += src << 8
            offset += 4
        elif op != 58 or out != target or src != target:  # TGETB
            continue
        op, _, slot, src = code[offset+8:offset+12]
        if op == 57 and src == target and slot < len(literals) and literals[slot] == 'name':
            names.add(str(number))
    return names.pop() if len(names) == 1 else None


def _scene_cues(blocks, valid, background_stems):
    """Use only the line's own literal IDs and asset names. Skip ambiguous matches."""
    result = {}
    for numbers, constants, name in blocks:
        ids = valid.intersection(numbers)
        if len(ids) != 1:
            continue
        ident = str(ids.pop())
        refs = {s for s in constants if s}
        cue = {}
        if name:
            cue['name'] = name
        if 'bgs_' in refs:
            scenes = {s.lower() for s in refs if s.lower() in background_stems}
            if len(scenes) == 1:
                cue['background'] = scenes.pop()
        portraits = {s.lower() for s in refs if s.startswith('story_') and
                     re.fullmatch(r'story_(?:shadow)?\d+[A-Za-z]?', s)}
        if not portraits and 'actors_' in refs:
            # A transition can mention both the previous and current sprite.
            # The expression or character effect names its own target explicitly.
            for prefix in ('actorSpriteSplit', 'characterEffect', 'actorSpriteComps'):
                ids_in_scene = {m[1].lower() for s in refs
                                if (m := re.fullmatch(prefix + r'(\d{4,6}[A-Za-z]?)', s))}
                if ids_in_scene:
                    break
            portraits = {'story_' + actor for actor in ids_in_scene}
        if len(portraits) == 1:
            cue['sprite'] = portraits.pop()
            expressions = {s for s in refs if re.fullmatch(r'split_\d+', s)}
            if len(expressions) == 1:
                cue['expression'] = expressions.pop()
        if ident in refs:
            voices = {s for s in refs if s.startswith('story_v_') and s+'.awb' in refs}
            if len(voices) == 1:
                cue['voice'] = voices.pop()
        if 'music' in refs and 'play' in refs:
            banks = {s for s in refs if s.startswith('bgm_') and s+'.awb' in refs}
            if len(banks) == 1:
                cue['music'] = banks.pop()
        if cue:
            result[ident] = cue
    return result


def _tables(raw, selected):
    """Read selected named blocks of Config. Each row has a little-endian ID and size."""
    count, = struct.unpack_from('<I', raw)
    pos = 4
    for _ in range(count):
        size, rows, label_size = struct.unpack_from('<III', raw, pos)
        end = pos + 4 + size
        pos += 12
        if end > len(raw) or pos + label_size > end:
            raise ValueError('Malformed Config table header')
        label = raw[pos:pos + label_size].decode('ascii')
        pos += label_size
        if label not in selected:
            pos = end
            continue
        for _ in range(rows):
            key, length = struct.unpack_from('<II', raw, pos)
            pos += 8
            if pos + length > end:
                raise ValueError('Truncated Config row')
            yield label, str(key), raw[pos:pos + length]
            pos += length
        if pos != end:
            raise ValueError('Unexpected Config table size')


def _config_data(inv):
    key = inv.paths.get('config.ys')
    if not key or not inv.entries[key].get('complete'):
        return b'\0\0\0\0'
    # Use the same Unity settings as the model loader, with an independent reader.
    from models import Library
    asset = Library(inv).bundle(key)
    obj = next((o for o in asset.objects.values()
                if o.type.name == 'TextAsset' and o.peek_name() == 'Config'), None)
    if obj is None:
        raise ValueError('Missing Config TextAsset')
    raw = obj.get_raw_data()
    name_size, = struct.unpack_from('<I', raw)
    off = (name_size + 7) & ~3
    length, = struct.unpack_from('<I', raw, off)
    if off + 4 + length > len(raw):
        raise ValueError('Truncated Config TextAsset')
    return raw[off + 4:off + 4 + length]


def _read(inv):
    maps, story, tips = {}, set(), {}
    from game_text import battle_dialogue
    inv._character_labels = {}
    ordered = []
    for table, code, payload in _tables(_config_data(inv), {'BattleTips', 'SceneMap', 'Story', 'charactor_param'}):
        if table == 'Story':
            story.add(code)
            continue
        fields = dict(_columns(payload))
        if table == 'charactor_param':
            inv._character_labels[code] = fields.get(6, b'').decode('utf-8')
            continue
        value = fields.get(2, b'').decode('utf-8')
        if table == 'SceneMap':
            maps[code] = value
            continue
        ordered.append((code, value))
        en = fields.get(3, b'').decode('utf-8')
        # A few EN slots still contain Chinese text or a numeric localization ID.
        if re.search(r'[\u4e00-\u9fff]', en) or re.fullmatch(r'\d{9}', en):
            en = ''
        if value or en:
            tips[code] = (_RICH_TEXT.sub('', value).strip(), _RICH_TEXT.sub('', en).strip())
    for code, text in battle_dialogue(inv, ordered).items():
        if code in tips and not tips[code][1] and not re.search(r'[\u4e00-\u9fff]', text):
            tips[code] = (tips[code][0], _RICH_TEXT.sub('', text).strip())
    return maps, story, tips


def _data(inv):
    # Inventory is replaced on refresh. Do not retain old inventories in a global LRU.
    if not hasattr(inv, '_story_data'):
        try:
            inv._story_data = _read(inv)
        except (OSError, KeyError, ValueError, struct.error, AttributeError, IndexError, TypeError) as exc:
            warnings.warn(f'Cannot read optional story data: {exc}', RuntimeWarning)
            inv._story_data = ({}, set(), {})
    return inv._story_data


def _heroes(inv):
    if not hasattr(inv, '_story_heroes'):
        inv._story_heroes = {match[1] for p in inv.paths if (match := _HERO_PATH.match(p))}
    return inv._story_heroes


def _stage(stage, maps, story):
    """Prefer explicit SceneMap references. Some dialogue-only stages have no map."""
    path = maps.get(stage, '')
    if m := _PLOT_PATH.match(path):
        return dict(series='Main Story', scene=stage, chapter='Chapter ' + str(int(m[1])))
    if m := _ACTIVITY_PATH.match(path):
        if stage in story or 'plot' in path.lower() or 'story' in path.lower():
            return dict(series='Event Story', scene=stage, chapter='Activity ' + str(int(m[1])))
    if not path and (m := _STAGE_ID.fullmatch(stage)) and int(m[1]) <= 29:
        return dict(series='Main Story', scene=stage, chapter='Chapter ' + str(int(m[1])))
    if stage in story and stage.startswith('5'):
        return dict(series='Event Story', scene=stage)
    return {}


def battle_tips(inv):
    """English entries keyed by the actual numeric BattleTips ID as a string."""
    return {code: en for code, (_, en) in _data(inv)[2].items() if en}


def tip_records(inv):
    """Both local languages. Group by scene and order numerically, not by archive."""
    if hasattr(inv, '_story_records'):
        return inv._story_records
    maps, story, tips = _data(inv)
    heroes = _heroes(inv)
    records = []
    stage_owners = _archive(inv).get('stageOwners', {})
    for code in sorted(tips, key=int):
        zh, en = tips[code]
        row = dict(id=code, en=en, zh=zh, series='Battle Tips')
        if code in heroes:
            row.update(series='Character Name', hero=code)
        elif len(code) == 9:
            if code[:4] in heroes and code[4:7] == '000':
                row.update(series='Character Voice', hero=code[:4])
            elif code[:3] in ('403', '405', '406', '431', '432') and code[3:7] in heroes:
                row.update(series='Skill Guide', hero=code[3:7])
            else:
                row.update(_stage(code[:7], maps, story))
                if owner := stage_owners.get(code[:7]):
                    row.update(chapter=owner, scene=code[:7],
                               series='Legacy' if owner.startswith('Legacy') else 'Main Story')
        records.append(row)
    inv._story_records = records
    return records


def _art_links(path, stem, local, declared, heroes):
    filename = stem + '.ys'
    if path.startswith(_BG):
        small = _CG_SMALL + filename
        # Some thumbnails were not downloaded, but are still named in the manifest.
        row = (dict(group='cg', series='Gallery Illustration') if small in declared
               else dict(group='bg', series='Story Background'))
        if small in local:
            row['preview'] = small
        return row
    if path.startswith(_CG_SMALL):
        row = dict(group='preview', series='Gallery Thumbnail')
        for folder in (_BG, _LOADING, 'textureconfig/chapter/'):
            if folder + filename in local:
                row['full'] = folder + filename
                break
        return row
    if path.startswith((_PORTRAIT, _EXPRESSION)):
        expression = path.startswith(_EXPRESSION)
        row = dict(group='portrait', series='Story Expression' if expression else 'Story Portrait')
        # 5-digit NPC identifiers overlap character prefixes and are never truncated.
        m = re.match(r'(?:story_)?(?:shadow)?(1\d{3})(?:\d{2})?(?!\d)', stem)
        if m and m[1] in heroes:
            row['hero'] = m[1]
        return row
    if path.startswith((_PLOT, 'textureconfig/chapter/bg_mainstory_', 'textureconfig/chapter/bg_sidestory_')):
        thumb = path.startswith(_PLOT + 's/')
        row = dict(group='preview' if thumb else 'bg', series='Story Cover')
        if m := re.match(r'bg_main(?:story)?_(\d+)', stem):
            row['chapter'] = 'Chapter ' + str(int(m[1]))
        if path.startswith(_PLOT):
            other = _PLOT + ('l/' if thumb else 's/') + filename
            if other in local:
                row['full' if thumb else 'preview'] = other
        return row
    if path.startswith('comsingle/textureconfig/uistoryimages/'):
        return dict(group='story', series='Story Item')
    return None


def story_links(inv):
    """Logical path to optional metadata. References point to locally available files."""
    if hasattr(inv, '_story_links'):
        return inv._story_links
    maps, story, _ = _data(inv)
    local = inv.paths | getattr(inv, 'art_paths', {})
    declared = set(getattr(inv, 'names', {}).values()) | set(local)
    heroes = _heroes(inv)
    links = {}
    for path in local:
        if not path.startswith(('comsingle/textureconfig/', 'textureconfig/', _TIMELINE, _VIDEO,
                                'comeffect/storytimeline/cutscenes/', 'qwworld/storygraph/')):
            continue
        stem = PurePosixPath(path).stem
        if path.startswith(_VIDEO):
            row = dict(group='scene', series='Story Cutscene')
            if m := re.match(r'(?:story_)?(\d{7})', stem):
                row.update(_stage(m[1], maps, story))
            if (m := re.match(r'story_2(1\d{3})\d{4}(?:_|$)', stem)) and m[1] in heroes:
                row.update(series='Character Story', hero=m[1])
        elif path.startswith(_TIMELINE):
            row = dict(group='chapter', series='Story Timeline')
            if m := re.match(r'(?:story_)?(\d{7})', stem):
                row.update(_stage(m[1], maps, story))
            if 'chapter' not in row:
                if m := re.search(r'/chapter(\d+)/', path):
                    row.update(series='Main Story', chapter='Chapter ' + str(int(m[1])))
                elif m := re.search(r'/activity(\d+)/', path):
                    row.update(series='Event Story', chapter='Activity ' + str(int(m[1])))
        elif path.startswith('comeffect/storytimeline/cutscenes/'):
            row = dict(group='chapter', series='Cutscene Timeline')
            if (m := re.match(r'story_(1\d{3})_', stem)) and m[1] in heroes:
                row['hero'] = m[1]
        elif path.startswith('qwworld/storygraph/'):
            row = dict(group='chapter', series='QW World')
        else:
            row = _art_links(path, stem, local, declared, heroes)
        if row:
            links[path] = row
    index = _archive(inv)
    for row in links.values():
        if label := index.get('stageOwners', {}).get(row.get('scene')):
            row['chapter'] = label
    for path, extra in index.get('assets', {}).items():
        if path in local:
            links.setdefault(path, {}).update(extra)
    # A gallery cover can have a different number from the chapter it illustrates.
    # Match the artwork declared in ChapterClientCfg, including shared paintings.
    if index.get('chapters'):
        owners = defaultdict(list)
        for label, item in index['chapters'].items():
            for path in item['covers']:
                owners[PurePosixPath(path).name].append(label)
        for path, row in links.items():
            if row.get('series') != 'Story Cover':
                continue
            row.pop('chapter', None)
            if labels := owners.get(PurePosixPath(path).name):
                row['chapters'] = labels
    inv._story_links = links
    return links


def _archive(inv):
    if not hasattr(inv, '_story_archive'):
        index = {}
        key = inv.paths.get('scripts64') or inv.paths.get('scripts32')
        if key:
            from inventory import CACHE
            cached_file = CACHE / f'stories-{key}.json'
            try:
                for path in (cached_file, _STORY_FILE):
                    if path.is_file():
                        cached = json.loads(path.read_bytes())
                        if cached.get('source') == key and cached.get('schema') == _STORY_SCHEMA:
                            index = cached
                            break
                if not index:
                    index = build_archive(inv)
                    with NamedTemporaryFile(dir=CACHE, delete=False, mode='w', encoding='utf8') as temp:
                        json.dump(index, temp, ensure_ascii=False, separators=(',', ':'))
                    Path(temp.name).replace(cached_file)
            except (OSError, ValueError, KeyError, TypeError, IndexError, struct.error, AttributeError) as exc:
                warnings.warn(f'Cannot read optional scene index: {exc}', RuntimeWarning)
        if index:
            # Keep the on-disk index independent of installed language packs.
            en = load_text(inv)
            zh = load_text(inv, 'zh_cn')
            def label(value):
                return _RICH_TEXT.sub('', resolve_text(value, en) or resolve_text(value, zh)).strip()

            for record in [*index['scenes'], *index['chapters'].values(), *index['assets'].values()]:
                if 'title' in record:
                    record['title'] = label(record['title']) or record.get('id', '')
                    if record.pop('sample', '') in en:
                        record['lang'] = 'en'
                for field in ('summary', 'subtitle', 'relation', 'quote'):
                    if field in record:
                        record[field] = label(record[field])
                if 'readings' in record:
                    record['readings'] = [dict(title=label(item['title']), text=text, hero=item['hero'])
                                          for item in record['readings'] if (text := label(item['text']))]
                for stage in record.get('stageList', []):
                    stage['summary'] = label(stage['summary'])
            index['stages'] = {k: label(v) for k, v in index['stages'].items()}
        inv._story_archive = index
    return inv._story_archive


def story_catalog(inv):
    """StoryCfg entries with verified StoryWordCfg fragments in the local archive."""
    return _archive(inv).get('scenes', [])


def _script_files(path):
    import UnityPy
    raw = path.read_bytes()
    bundle = UnityPy.load(raw[raw.index(b'UnityFS\0', 0, 128):])
    return {p.split('/game/')[1]: ref for p, ref in bundle.assets[0].container.items()
            if '/game/' in p and p.split('/game/')[1].startswith(('config/', 'storyconfig/'))}


def _bytes(ref):
    raw = ref.deref().get_raw_data()
    off = (struct.unpack_from('<I', raw)[0] + 7) & ~3
    size, = struct.unpack_from('<I', raw, off)
    return raw[off+4:off+4+size]


def _rows(files, table):
    return (t for t in lua_constants(_bytes(files['config/'+table+'.lua.bytes']))
            if isinstance(t, dict) and 'id' in t)


def _words(files):
    for key in sorted(files):
        if re.fullmatch(r'config/storywordcfg\d*\.lua\.bytes', key):
            yield from _rows(files, key[7:-10])


def story_words(inv):
    """Keep localizations with the inventory that supplied their IDs."""
    with _WORD_LOCK:
        if not hasattr(inv, '_story_words'):
            source = _archive(inv).get('source')
            if not source:
                return {}
            en = load_text(inv)
            zh = load_text(inv, 'zh_cn')
            inv._story_words = {
                r['id']: (resolve_text(r['content'], zh), r.get('speaker', ''),
                          r.get('prefab_name', ''), en.get(r['content'], ''))
                for r in _words(_script_files(inv.asset_path(source))) if r.get('content')}
        return inv._story_words


def story_lines(inv, scene):
    """Resolve the scene by exact PlayID references, without evaluating game code."""
    index = _archive(inv)
    ranges = index.get('lines', {}).get(str(scene), [])
    if not ranges:
        return []
    words = story_words(inv)
    cues = index.get('cues', {}).get(str(scene), {})
    en, zh = load_text(inv), load_text(inv, 'zh_cn')
    heroes = _heroes(inv)
    rows = []
    for lo, hi in ranges:
        for line in range(lo, hi+1):
            if line not in words:
                continue
            content, speaker, prefab, translation = words[line]
            cue = cues.get(str(line), {})
            name = index.get('speakers', {}).get(cue.get('name'), '')
            native = resolve_text(name, zh) or speaker or ''
            row = dict(id=str(line), zh=_RICH_TEXT.sub('', content).strip(),
                       speaker=en.get(name) or native)
            if translation:
                row['en'] = _RICH_TEXT.sub('', translation).strip()
            if native and native != row['speaker']:
                row['speakerZh'] = native
            if not row['zh'] and not row.get('en'):
                row['unavailable'] = True
            for field in ('background', 'music', 'sprite', 'expression', 'voice'):
                if field in cue:
                    row[field] = cue[field]
            if (model := re.fullmatch(r'(\d+[A-Za-z]?)ui_story', prefab or '')):
                row.setdefault('sprite', 'story_' + model[1].lower())
            if (m := re.fullmatch(r'story_(1\d{3})(?:\d{2})?', row.get('sprite', ''))) and m[1] in heroes:
                row['hero'] = m[1]
            rows.append(row)
    return rows


def _ranges(numbers):
    spans = []
    for n in sorted(numbers):
        if spans and n == spans[-1][1]+1:
            spans[-1][1] = n
        else:
            spans.append([n, n])
    return spans


def _chapter(number):
    if number == 11113:
        return 'Chapter 13: Interlude'
    if 10000 < number < 12000:
        return 'Chapter ' + str(number % 100)
    return 'Event ' + str(number) if number else ''


def _literal_groups(files, name):
    """LuaJIT stores the child arrays immediately before their enclosing row.

    Only the final array is used below. Each call site validates the expected ID
    type against a separate catalog. Unknown or incomplete groups stay separate.
    """
    ref = files.get('config/' + name + '.lua.bytes')
    if not ref:
        return
    group = []
    for row in lua_constants(_bytes(ref)):
        if isinstance(row, dict) and 'id' in row:
            yield row, group
            group = []
        elif isinstance(row, dict) and row.get(0) is None:
            group = [row[i] for i in range(1, len(row)) if i in row]
        else:
            group = []


def _personal_records(files, chapters, heroes):
    """Use HeroRecordCfg's form list; identical localized names are not evidence."""
    owners, relations = {}, {}

    def book(code):
        primary = owners.get(code, code)
        name = 'Character ' + primary
        return chapters.setdefault(name, dict(id=primary, title='', hero=primary, readings=[],
                                               covers=[f'textureconfig/character/portrait/{primary}.ys']))

    for row, group in _literal_groups(files, 'herorecordcfg'):
        code = str(row['id'])
        if code not in heroes:
            continue
        forms = [str(n) for n in group if str(n) in heroes]
        if code not in forms:
            forms = [code]
        for form in forms:
            owners[form] = code
        chapter = book(code)
        chapter.update(title=row.get('name', ''), forms=forms, quote=row.get('plot_tip', ''))
        for n in range(1, 6):
            if text := row.get(f'heart_chain{n}'):
                chapter['readings'].append(dict(title=f'Heart Link {n}', text=text, hero=code))
    for table in ('heroanedotecfg', 'weddingcfg', 'herorelationcfg'):
        for row, _ in _literal_groups(files, table):
            code = str(row.get('main_hero_id', row['id']))
            if code not in heroes:
                continue
            if table == 'heroanedotecfg' and row.get('anecdote'):
                book(code)['readings'].append(dict(title=row.get('name'), text=row['anecdote'], hero=code))
            if table == 'weddingcfg':
                for n in (1, 2):
                    if text := row.get(f'wedding_record{n}'):
                        book(code)['readings'].append(dict(title=f'Wedding record {n}', text=text, hero=code))
                if row.get('read_story_id'):
                    relations[row['read_story_id']] = dict(hero=code)
            if table == 'herorelationcfg' and row.get('story_id'):
                other = str(row.get('relate_hero_id'))
                relations[row['story_id']] = dict(hero=code, relation=row.get('relation_des', ''),
                                                   people=[code, other] if other in heroes else [code])
    return owners, relations


def _chapter_stages(files, chapters, stages, stage_tips):
    owners, legacy = {}, {}
    sections = {row['id']: (row, group) for row, group in _literal_groups(files, 'chaptercfg')}
    group_map = {row['id']: group for row, group in _literal_groups(files, 'chapterclientcfg')}
    for n in range(6):
        # Global 213 retains both opening arcs. 103XX is the collected story,
        # 101XX is a separate earlier stage set whose header only exists in ChapterCfg.
        old = 10100+n
        if old in sections and old not in group_map and 10300+n in group_map:
            label = 'Legacy chapter ' + str(n)
            chapters[label] = dict(id=str(old), title=sections[old][0].get('subhead') or label, covers=[])
            legacy[str(old)] = label
    for label, meta in chapters.items():
        if not label.startswith(('Chapter ', 'Legacy chapter ')):
            continue
        number = int(meta['id'])
        members = group_map.get(number, [number])
        if number not in members:
            members = [number]
        stages_in_book = []
        for member in members:
            if member not in sections:
                continue
            _, stage_ids = sections[member]
            for stage in stage_ids:
                key = str(stage)
                if key not in stages or key in owners:
                    continue
                owners[key] = label
                stages_in_book.append(dict(id=key, summary=stage_tips.get(key, '')))
        if stages_in_book:
            meta['stageList'] = stages_in_book
    return owners, legacy


def build_archive(inv):
    """Regenerate metadata after changing the local PC scripts64 bundle."""
    key = inv.paths.get('scripts64') or inv.paths['scripts32']
    files = _script_files(inv.asset_path(key))
    heroes = _heroes(inv)
    words = {row['id']: row['content'] for row in _words(files) if row.get('content')}
    valid = set(words)
    speakers = ({str(row['id']): row['name'] for row in _rows(files, 'storynamecfg') if row.get('name')}
                if 'config/storynamecfg.lua.bytes' in files else {})
    collections = {row['id']: row for row in _rows(files, 'collectstorycfg')}
    by_id = {row['id']: row for row in _rows(files, 'storycfg')}
    assets = defaultdict(dict)
    backgrounds = {PurePosixPath(p).stem: p for p in inv.names.values() if p.startswith(_BG)}
    for p in _rows(files, 'collectpicturecfg'):
        path = backgrounds.get(p['picture'].lower())
        if not path:
            continue
        extra = assets[path]
        extra.update(group='cg', pictureId=str(p['id']))
        if p.get('chapter_id'):
            extra['chapter'] = _chapter(p['chapter_id'])
        if str(p.get('wedding_role_id')) in heroes:
            extra['hero'] = str(p['wedding_role_id'])
        if p['type'] == 2 and str(p['id'])[1:5] in heroes:
            extra['hero'] = str(p['id'])[1:5]
    chapters = {}
    if 'config/chapterclientcfg.lua.bytes' in files:
        used = {c['chapter_client_id'] for c in collections.values() if c.get('chapter_client_id')}
        for row in _rows(files, 'chapterclientcfg'):
            number = row['id']
            if number not in used and number != 10300:
                continue
            label = _chapter(number)
            covers = []
            for field in ('chapter_paint_2', 'chapter_paint'):
                if row.get(field):
                    path = 'textureconfig/chapter/' + row[field].lower() + '.ys'
                    covers.append(path)
                    # Several chapters can reuse a painting, even with different numbers.
                    assets[path].setdefault('chapters', []).append(label)
            chapters[label] = dict(id=str(number), title=row.get('name') or label, covers=covers,
                                   subtitle=row.get('desc', ''), recommended=row.get('recommend_order', 0))
            if row.get('activity_id'):
                chapters[label]['activity'] = str(row['activity_id'])
    stages, stage_tips = {}, {}
    if 'config/battlechapterstagecfg.lua.bytes' in files:
        for row in _rows(files, 'battlechapterstagecfg'):
            code = str(row['id'])
            if not _STAGE_ID.fullmatch(code):
                continue
            stages[code] = row.get('name', '')
            stage_tips[code] = row.get('tips', '')
            if row.get('background_1'):
                path = 'textureconfig/stage_s/' + row['background_1'].lower() + '.ys'
                assets[path].setdefault('stages', []).append(code)
    stage_owners, legacy = _chapter_stages(files, chapters, stages, stage_tips)
    owners, relations = _personal_records(files, chapters, heroes)
    archive = dict(schema=_STORY_SCHEMA, source=key, scenes=[], lines={}, assets=assets,
                   chapters=chapters, stages=stages, speakers=speakers, cues={}, stageOwners=stage_owners)
    for code, row in sorted(by_id.items()):
        ident = str(code)
        coll = collections.get(code, {})
        chapter = _chapter(coll.get('chapter_client_id', 0))
        series = {1: 'Main Story', 2: 'Event Story', 3: 'Side Story'}.get(coll.get('type'), 'Side Story')
        detail = dict(relations.get(code, {}))
        if row.get('desc'):
            detail['summary'] = row['desc']
        if coll.get('activity'):
            detail['activity'] = str(coll['activity'])
        if len(ident) == 9 and ident.startswith('2') and ident[1:5] in heroes:
            detail.setdefault('hero', ident[1:5])
        if not chapter and (hero := detail.get('hero')):
            series = 'Character Story'
            chapter = 'Character ' + owners.get(hero, hero)
        if not chapter and len(ident) == 9:
            if ident[:5] in legacy and ident[:7] in stages:
                chapter, series = legacy[ident[:5]], 'Legacy'
            elif ident.startswith(('10100', '10300')):
                chapter, series = 'Chapter 0', 'Main Story'
        script = files.get('storyconfig/story'+ident+'.lua.bytes')
        blocks = []
        literals = {s for s in lua_constants(_bytes(script), cues=blocks) if isinstance(s, str)} if script else set()
        video = row.get('videoPath')
        if not video and row.get('videoType') == 1:
            movies = {s for s in literals if re.fullmatch(r'SofdecAsset/story/[\w.-]+\.usm', s)}
            if len(movies) == 1:
                video = movies.pop()
        if video:
            extra = assets[video]
            extra['storyId'] = ident
            extra['title'] = row.get('name') or ident
            extra['order'] = coll.get('order')
            extra.update(detail)
            if chapter:
                extra.update(chapter=chapter, series=series)
        lines = {int(s[4:]) for s in literals if re.fullmatch(r'Play\d+', s)} & valid
        if not lines:
            continue
        data = dict(id=ident, title=row.get('name') or ident, chapter=chapter,
                    series=series, count=len(lines), order=coll.get('order'))
        if re.fullmatch(r'[a-fA-F0-9]{32}', words[min(lines)]):
            data['sample'] = words[min(lines)]
        if (len(ident) == 9 and ident[:7] in stages
                and stage_owners.get(ident[:7], _chapter(int(ident[:5]))) == chapter):
            data['scene'] = ident[:7]
        data.update(detail)
        archive['scenes'].append(data)
        archive['lines'][ident] = _ranges(lines)
        cues = _scene_cues(blocks, lines, backgrounds)
        archive['cues'][ident] = cues
        stems = {s.lower() for s in literals if re.fullmatch(r'[A-Z]+\d+[A-Za-z]?(?:_blur)?', s)}
        stems.update(cue['background'] for cue in cues.values() if 'background' in cue)
        for stem in sorted(stems):
            if stem in backgrounds:
                assets[backgrounds[stem]].setdefault('stories', []).append(ident)
    if not archive['scenes']:
        raise ValueError('No verified scenes, keeping the previous index')
    return archive


if __name__ == '__main__':
    from inventory import Inventory
    result = build_archive(Inventory())
    print(result['source'], len(result['scenes']), sum(s['count'] for s in result['scenes']),
          len(result['assets']), sum('stories' in a for a in result['assets'].values()))
    temp = _STORY_FILE.with_suffix('.tmp')
    temp.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    temp.replace(_STORY_FILE)
