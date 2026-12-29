"""Join the selected installation's handbook tables, without running game scripts."""
from collections import defaultdict
import json
import struct
import warnings

from game_text import load_text, resolve_text
from inventory import ROOT
from story_index import _RICH_TEXT, _bytes, _data, _script_files, lua_constants

_COVERS = {'hero': 'icon_hero', 'opponents': 'icon_enemy', 'sigils': 'icon_equip',
           'story': 'icon_plot', 'music': 'icon_music', 'functors': 'icon_servant',
           'world': 'icon_world', 'illustrations': 'icon_illustration', 'background': 'bg_00007'}
_PICTURE_GROUPS = {1: 'Main story', 2: 'Character stories', 3: 'Events', 4: 'Special',
                   5: 'Loading screens', 6: 'Locations'}
_READ_ERRORS = (OSError, KeyError, ValueError, TypeError, IndexError, AttributeError,
                EOFError, struct.error)


def _picture(inv, *paths):
    for path in paths:
        key = inv.paths.get(path)
        item = inv.entries.get(key, {})
        if item.get('complete') and item.get('counts', {}).get('28') == 1:
            return key
    return None


def picture_keys(gallery_data):
    """Include the dedicated handbook illustrations in both CDN image sizes."""
    images = set(gallery_data.get('covers', {}).values())
    for section in ('world', 'opponents', 'music', 'illustrations'):
        for item in gallery_data.get(section, []):
            images.update((item.get('cover'), item.get('full')))
    return images - {None, ''}


def _table(files, name, key='id'):
    ref = files.get(f'config/{name}.lua.bytes')
    if ref is None:
        return []
    try:
        return sorted((row for row in lua_constants(_bytes(ref))
                       if isinstance(row, dict) and isinstance(row.get(key), int)),
                      key=lambda row: row[key])
    except _READ_ERRORS as error:
        warnings.warn(f'Cannot read handbook table {name}: {error}', RuntimeWarning)
        return []


def _world(files, text):
    # Keep glossary IDs, stage archive IDs and scene numbers in separate namespaces.
    groups = {r['define']: text(r.get('desc')) for r in _table(files, 'tipscfg')
              if str(r.get('define', '')).startswith('COLLECT_WORD_TYPE_')}
    for row in _table(files, 'collectwordcfg'):
        group = groups.get(f"COLLECT_WORD_TYPE_{row.get('type')}")
        yield dict(id=str(row['id']), title=text(row.get('name')), detail=text(row.get('desc')),
                   group=group or f"Worldview {row.get('type', '')}".strip(), source='Worldview')

    tags = {r['tag_id']: text(r.get('tag_name'))
            for r in _table(files, 'stagearchivescollecttagcfg', 'tag_id')}
    chats = defaultdict(list)
    for row in _table(files, 'stagearchivescollectmomotalkcfg'):
        line = text(row.get('speaker_desc'))
        if line:
            chats[row.get('momotalk_plot_id')].append(dict(speaker=text(row.get('speaker_name')),
                                                           text=line, side=row.get('speaker_position')))
    records = {}
    for row in _table(files, 'stagearchivescollectcfg', 'archive_id'):
        code = row['archive_id']
        record = dict(id=str(code), title=text(row.get('name')), detail=text(row.get('desc')),
                      group=tags.get(row.get('tag_id')) or 'Files', source='Records')
        param = row.get('archive_parameter')
        if row.get('archive_type') == 3 and param:
            record['story'] = str(param)
        if row.get('archive_type') == 4 and param in chats:
            record['chat'] = chats[param]
        records[code] = record
    for row in _table(files, 'stagearchivecfg'):
        code = row['id']
        title, detail = text(row.get('name')), text(row.get('desc'))
        # Some collection records reprint a stage document. Retain the alternate
        # wording when it really differs, and preserve the original stage link.
        if code not in records:
            records[code] = dict(id=str(code), title=title, detail=detail,
                                 group='Stage documents', source='Records')
        record = records[code]
        if detail and detail != record['detail']:
            record['alternate'] = dict(title=title, detail=detail)
        if row.get('unlock_by_stage_id'):
            record['stage'] = str(row['unlock_by_stage_id'])
    yield from records.values()


def _opponents(inv, files, text):
    source = ROOT / 'data/enemies.json'
    names = json.loads(source.read_text('utf-8-sig')) if source.is_file() else {}
    tips = _data(inv)[2]
    listing = {r['id']: r.get('hide') for r in _table(files, 'collectmonstercfg')}
    for row in _table(files, 'monstercfg'):
        code = str(row['id'])
        original, english = tips.get(code, ('', ''))
        name = text(row.get('name')) or text(english)
        title = name or names.get(code) or text(original)
        info = [text(row.get('information'+str(n))) for n in range(1, 4)]
        skills = [(text(row.get('skill'+str(n))), text(row.get('skill_desc'+str(n))))
                  for n in range(1, 7)]
        yield dict(id=code, title=title, original=text(original),
                   reference=bool(not name and names.get(code)),
                   group={0: 'Standard', 1: 'Elite', 2: 'Boss'}.get(row.get('type'), 'Other'),
                   hidden=bool(listing.get(row['id'])), detail=text(row.get('desc')),
                   info=[item for item in info if item],
                   skills=[dict(title=s, detail=d) for s, d in skills if s or d],
                   cover=_picture(inv, f'textureconfig/illustratedhandbook/boss/{code}.ys'))


def _music(inv, files, text):
    albums = {}
    for row in _table(files, 'musicalbumrecordcfg'):
        cover = str(row.get('cover', '')).lower()
        albums[row['id']] = (text(row.get('albumName')) or text(row.get('verName')),
                             _picture(inv, f'textureconfig/illustratedhandbook/musiccd/{cover}.ys'))
    for row in _table(files, 'musicrecordcfg'):
        album, cover = albums.get(row.get('album'), ('', None))
        # Cue name and cue sheet can differ, and several tracks can share a bank.
        sheet = row.get('cuesheet')
        key = inv.paths.get(f'{sheet}.acb') if sheet else None
        if inv.entries.get(key, {}).get('format') != '40555446':
            key = None
        yield dict(id=str(row['id']), title=text(row.get('musicName')), detail=text(row.get('detail')),
                   group=album or 'Other music', album=str(row.get('album', '')),
                   author=text(row.get('authorName')), cover=cover, bank=key,
                   cue=str(row.get('cueName') or ''))


def _illustrations(inv, files, text):
    for row in _table(files, 'collectpicturecfg'):
        stem = row.get('picture')
        if not stem or not isinstance(stem, str):
            continue
        # Config uses upper-case painting IDs, the manifest uses lower-case stems.
        # A matching handbook thumbnail is common even when the full art is absent.
        filename = stem.lower()+'.ys'
        folder = 'loading/' if row.get('type') == 5 else 'background/'
        full = _picture(inv, 'comsingle/textureconfig/'+folder+filename)
        if not full:
            full = getattr(inv, 'art_paths', {}).get('comsingle/textureconfig/'+folder+filename)
        thumb = _picture(inv, 'comsingle/textureconfig/illustratedhandbook/collect_s/'+filename)
        yield dict(id=str(row['id']), title=text(row.get('name')), detail=text(row.get('desc')),
                   group=_PICTURE_GROUPS.get(row.get('type'), 'Other'), stem=stem,
                   chapterId=str(row.get('chapter_id') or ''), cover=thumb or full, full=full)


def build(inv):
    if hasattr(inv, '_gallery'):
        return inv._gallery
    covers = {name: _picture(inv, f'texturebg/illustratedhandbook/{file}.ys')
              for name, file in _COVERS.items()}
    result = dict(covers=covers, world=[], opponents=[], music=[], illustrations=[])
    key = inv.paths.get('scripts64') or inv.paths.get('scripts32')
    if key:
        try:
            files = _script_files(inv.asset_path(key))
            translations = load_text(inv) or load_text(inv, 'zh_cn')

            def text(value):
                return _RICH_TEXT.sub('', resolve_text(value, translations)).replace('\\n', '\n').strip()

            for name, records in [('world', _world(files, text)),
                                  ('opponents', _opponents(inv, files, text)),
                                  ('music', _music(inv, files, text)),
                                  ('illustrations', _illustrations(inv, files, text))]:
                try:
                    result[name].extend(records)
                except _READ_ERRORS as error:
                    warnings.warn(f'Cannot read {name} entries: {error}', RuntimeWarning)
        except _READ_ERRORS as error:
            warnings.warn(f'Cannot read handbook scripts: {error}', RuntimeWarning)
    inv._gallery = result
    return result
