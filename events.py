"""Read the event handbook from the selected build's activity tables.

Activity IDs, chapter IDs, scene IDs and stage IDs belong to separate namespaces.
No calendar is inferred from filenames, IDs, release themes or the current date.
"""
from collections import defaultdict
import re
import struct
import warnings

from gallery import _picture, _table, _READ_ERRORS
from game_text import load_text, resolve_text
from story_index import _archive, _bytes, _chapter, _data, _script_files, _varint, lua_constants, _RICH_TEXT


def _literal_arrays(raw):
    """Recognize named list literals in single-prototype LuaJIT configuration tables.

    The rows and array elements are already literals in lua_constants. The only
    extra data needed is *which* list belongs to a field. Match consecutive
    table constructors and their string keys. Never execute instructions, follow
    branches, read globals or substitute a nearby array for a missing reference.
    """
    constants = list(lua_constants(raw))[::-1]
    _, pos = _varint(raw, 4)
    size, pos = _varint(raw, pos)
    if not size or raw[pos+size:] != b'\0':
        return
    count, pos = _varint(raw, pos+4)
    _, pos = _varint(raw, pos)
    ncode, pos = _varint(raw, pos)
    if count != len(constants) or pos+4*ncode > len(raw):
        return
    code = list(struct.iter_unpack('<BBBB', raw[pos:pos+4*ncode]))

    def literal(op):
        return constants[op[2]+256*op[3]]

    for idx, op in enumerate(code):
        if op[:2] != (0x35, 1):  # TDUP for an entire row.
            continue
        row = literal(op)
        if not isinstance(row, dict) or 'id' not in row:
            continue
        j = idx+1
        while j+1 < len(code) and code[j][:2] in ((0x35, 2), (0x34, 2)):
            # Either a literal list, or an array of literal [item, quantity] pairs.
            array = literal(code[j]) if code[j][0] == 0x35 else {}
            if not isinstance(array, dict):
                break
            values = [array[n] for n in range(1, len(array)) if n in array]
            j += 1
            while (j+1 < len(code) and code[j][:2] == (0x35, 3)
                   and code[j+1] == (0x3e, 3, len(values)+1, 2)):
                values.append(literal(code[j]))
                j += 2
            if j < len(code) and code[j][:2] == (0x3d, 2) and code[j][3] == 1:  # TSETS
                field = constants[code[j][2]]
            elif j+1 < len(code) and code[j][:2] == (0x27, 3) and code[j+1] == (0x3c, 2, 3, 1):
                field = literal(code[j])  # KSTR + TSETV when a name needs a wider offset.
                j += 1
            else:
                break
            if isinstance(field, str) and field not in row:
                row[field] = values
            j += 1
        yield row


def _indexed(files, name):
    ref = files.get(f'config/{name}.lua.bytes')
    if ref is None:
        return {}
    try:
        records = {r['id']: r for r in _literal_arrays(_bytes(ref))}
        if records:
            return records
    except _READ_ERRORS as error:
        warnings.warn(f'Cannot read {name} list fields: {error}', RuntimeWarning)
    return {r['id']: r for r in _table(files, name)}


def picture_keys(events):
    result = set()
    for event in events:
        result.add(event.get('cover'))
        result.update(event.get('images', []))
        for field in ('stages', 'rewards'):
            result.update(r.get('cover') for r in event.get(field, []))
    return result - {None, ''}


def _items(inv, files, text):
    items = {}
    for filename in files:
        if not re.fullmatch(r'config/itemcfg\d*\.lua\.bytes', filename):
            continue
        for row in _table(files, filename[7:-10]):
            name = text(row.get('name'))
            icon = str(row.get('icon') or '')
            if name:
                items[row['id']] = (name, _picture(inv, f'textureconfig/item_l/{icon}.ys',
                                                    f'textureconfig/item_s/{icon}.ys'))
    return items


def _missions(files, items, text):
    tasks = defaultdict(list)
    for filename in sorted(files):
        if not re.fullmatch(r'config/assignmentcfg\d*\.lua\.bytes', filename):
            continue
        for row in _indexed(files, filename[7:-10]).values():
            aid = row.get('activity_id')
            detail = text(row.get('desc'))
            if not aid or not detail:
                continue
            rewards = []
            for reward in row.get('reward') or []:
                if isinstance(reward, dict) and reward.get(1) in items and isinstance(reward.get(2), int):
                    rewards.append(dict(id=str(reward[1]), title=items[reward[1]][0], amount=reward[2]))
            tasks[aid].append(dict(id=str(row['id']), activity=str(aid), title=text(row.get('name')),
                                   detail=detail, rewards=rewards))
    return tasks


def _side_stages(files, stage_ids, scene_ids, story):
    """Resolve minigame stages through their specific tables, avoiding ID collisions."""
    for relation, targets in (
        ('activityhodurcfg', ('battlehodurstagecfg',)),
        ('ashshootstagecfg', ('battleashshootstagecfg',)),
        ('activityslayercfg', ('battleslayerstagecfg',)),
        ('activityparkourcfg', ('battleparkourstagecfg',)),
        ('seawarfarestagecfg', ('battleseawarfarestagecfg',)),
        ('activityptrepeatcfg', ('battleactivityptstagecfg',)),
        ('activitypt2cfg', ('battleactivityptstagev2normalcfg', 'battleactivityptstagev2hardcfg',
                            'battleactivityptstagev2challengecfg')),
        ('activitywhackmolecfg', ('battlewhackmolestagecfg',)),
        ('activityracetrialcfg', ('battleracetrialstagecfg',)),
        ('activityrhythmgamecfg', ('battlerhythmgamestagecfg',)),
    ):
        levels = {x['id']: x for target in targets for x in _table(files, target)}
        for row in _table(files, relation, 'activity_id'):
            code = row.get('stage_id')
            if code in levels:
                stage_ids[row['activity_id']][code] = levels[code]
    for name in ('activitytankcfg', 'mergeballstagecfg', 'pinballstagecfg', 'activitygeneralitystagecfg',
                 'bloodcardgamestagecfg', 'simbusinessstagecfg', 'activitytetrisgamestagecfg'):
        for row in _table(files, name, 'stageID' if name == 'activitytetrisgamestagecfg' else 'id'):
            aid = row.get('main_activity_id') or row.get('activity_id')
            code = row.get('stage_id') or row.get('stageID') or row.get('id')
            if not aid or not code:
                continue
            if row.get('name') or row.get('desc') or row.get('barrier_desc'):
                stage_ids[aid][code] = row
            for field in ('start_story', 'end_story', 'pre_story', 'post_story'):
                if row.get(field) in story:
                    scene_ids[aid].setdefault(row[field], None)


def _activities(inv, files, text):
    activities = _indexed(files, 'activitycfg')
    if not activities:
        return []
    entrance = _indexed(files, 'activityentracecfg')
    clients = _indexed(files, 'chapterclientcfg')
    chapters = _indexed(files, 'chaptercfg')
    story = {r['id']: r for r in _table(files, 'storycfg')}
    stages = {r['id']: r for name in ('battleactivitystorystagecfg', 'battlechapterstagecfg')
              for r in _table(files, name)}
    items = _items(inv, files, text)
    missions = _missions(files, items, text)
    parents, themes = defaultdict(list), {}
    related = defaultdict(dict)
    scene_ids, stage_ids = defaultdict(dict), defaultdict(dict)
    chapter_scenes, own_scenes = defaultdict(dict), defaultdict(set)
    chapter_art, scene_art = defaultdict(list), defaultdict(list)
    cover_icons, banners = {}, {}

    def activity_title(aid):
        row = activities.get(aid, {})
        return text(row.get('remark')) or text(row.get('name'))

    for aid, activity in activities.items():
        for child in activity.get('sub_activity_list') or []:
            if child in activities:
                parents[child].append(aid)
        cover_icons[aid] = _picture(inv, f'textureconfig/versionui/activityiconui/{aid}.ys')
    for aid, row in entrance.items():
        if activity_title(aid):
            themes[row.get('theme')] = activity_title(aid)
        icons = []
        for icon in row.get('icon_list') or []:
            stem = str(icon).lower()
            icons.append(_picture(inv, f'i18nimg/activity/{stem}@en.ys', f'i18nimg/activity/{stem}.ys'))
        banners[row.get('theme')] = list(filter(None, icons))
        if row.get('story_id') in story:
            scene_ids[aid][row['story_id']] = 0

    # A story collection may have separate event IDs for Part I and Part II.
    # Respect those boundaries even if the two parts share a chapter painting.
    for row in _table(files, 'collectstorycfg'):
        aid, chapter = row.get('activity'), row.get('chapter_client_id')
        if chapter:
            chapter_scenes[chapter][row['id']] = row.get('order')
        if aid:
            scene_ids[aid][row['id']] = row.get('order')
            if chapter:
                related[aid][chapter] = None
                own_scenes[chapter].add(aid)
    for row in _table(files, 'activitychapterpagecfg'):
        if row.get('chapter_client_id') in clients:
            related[row['id']][row['chapter_client_id']] = None
    for code, client in clients.items():
        if client.get('activity_id'):
            related[client['activity_id']][code] = None
    for aid, links in related.items():
        for code in links:
            if aid not in own_scenes[code]:
                scene_ids[aid].update(chapter_scenes[code])
            for chapter_id in clients.get(code, {}).get('chapter_list') or []:
                chapter = chapters.get(chapter_id, {})
                if len(own_scenes[code]) > 1 and chapter.get('activity_id') != aid:
                    continue
                for stage in chapter.get('section_id_list') or []:
                    if stage in stages:
                        stage_ids[aid][stage] = stages[stage]
    for row in _indexed(files, 'activitystorychaptercfg').values():
        for stage in row.get('stage_list') or []:
            if stage in stages:
                stage_ids[row['activity_id']][stage] = stages[stage]
    _side_stages(files, stage_ids, scene_ids, story)
    for name in ('activitylimitedskinstorycfg', 'activitypuzzlecfg', 'activitysandplaycfg',
                 'activityspringfestivalcoupletscfg'):
        for row in _table(files, name, 'activity_id'):
            aid = row.get('main_activity_id') or row.get('activity_id')
            if aid and row.get('story_id') in story:
                scene_ids[aid].setdefault(row['story_id'], None)

    for row in _table(files, 'collectpicturecfg'):
        if row.get('chapter_id') and row.get('picture'):
            stem = row['picture'].lower()
            key = _picture(inv, f'comsingle/textureconfig/background/{stem}.ys',
                           f'comsingle/textureconfig/illustratedhandbook/collect_s/{stem}.ys')
            if key:
                chapter_art[row['chapter_id']].append(key)
    movie_paths = {}
    for path, meta in _archive(inv).get('assets', {}).items():
        if meta.get('storyId') and path.endswith('.usm'):
            movie_paths[str(meta['storyId'])] = path
        if meta.get('stories') and (key := _picture(inv, path)):
            for scene in meta['stories']:
                scene_art[str(scene)].append(key)

    maps = _data(inv)[0]
    result = []
    for aid, activity in activities.items():
        theme = activity.get('activity_theme')
        if not theme:
            continue
        direct = list(related[aid])
        # A flyer for a character profile alone is not a standalone event.
        has_icon = cover_icons[aid] and activity.get('activity_template') != 213
        if not (direct or scene_ids[aid] or stage_ids[aid] or activity.get('reward_show')
                or activity.get('reward_show_permanent') or has_icon or aid in entrance):
            continue
        # An event page and its immediate activity can expose the exact same
        # collection. Keep the child ID under the parent when it adds no content.
        if (direct and not activity.get('reward_show') and not activity.get('reward_show_permanent')
                and not activity.get('sub_activity_list')
                and any(related[parent] == related[aid] and scene_ids[parent] == scene_ids[aid]
                        and stage_ids[parent] == stage_ids[aid] for parent in parents[aid])):
            continue
        original = text(activity.get('name'))
        chapter_title = next((text(clients[c].get('name')) for c in direct if c in clients), '')
        split = any(len(own_scenes[c]) > 1 for c in direct)
        title = (original if split else chapter_title) or activity_title(aid)
        if not title:
            continue
        images = [_picture(inv, f'texturebg/activity_theme/theme_bg_{aid}.ys')]
        for c in direct:
            for field in ('chapter_paint_2', 'chapter_paint'):
                stem = str(clients.get(c, {}).get(field) or '').lower()
                if stem and not stem.endswith('_temporary'):
                    images.append(_picture(inv, f'textureconfig/chapter/{stem}.ys',
                                           f'textureconfig/illustratedhandbook/itemplot_l/{stem}.ys'))
            images.extend(chapter_art[c])
        if aid in entrance:
            images.extend(banners.get(theme, []))
        scenes = []
        for sid, order in sorted(scene_ids[aid].items(), key=lambda p: (p[1] is None, p[1], p[0])):
            row = story.get(sid, {})
            video = inv.paths.get(row.get('videoPath') or movie_paths.get(str(sid)))
            if inv.entries.get(video, {}).get('format') != '43524944':
                video = None
            scenes.append(dict(id=str(sid), title=text(row.get('name')), detail=text(row.get('desc')),
                               order=order, video=video))
            images.extend(scene_art[str(sid)])
        levels = []
        for code, row in stage_ids[aid].items():
            stem = str(row.get('background_1') or '').lower()
            cover = _picture(inv, f'textureconfig/stage_s/{stem}.ys') if stem else None
            if row.get('map_name'):
                cover = _picture(inv, 'texturebg/activity_summerrace/'+row['map_name'].lower()+'.ys')
            levels.append(dict(id=str(code), title=text(row.get('name')),
                               detail=text(row.get('tips') or row.get('desc') or row.get('barrier_desc')),
                               cover=cover,
                               map=maps.get(str(code), '')))
        images += [cover_icons[aid], *(x['cover'] for x in levels)]
        images = list(dict.fromkeys(filter(None, images)))

        children = [code for code in activity.get('sub_activity_list') or [] if code in activities]
        rewards = []
        regular = activity.get('reward_show') or []
        permanent = activity.get('reward_show_permanent') or []
        for code in dict.fromkeys([*regular, *permanent]):
            if code in items:
                rewards.append(dict(id=str(code), title=items[code][0], cover=items[code][1],
                                    permanent=code in permanent, regular=code in regular))
        sources = dict.fromkeys([aid, *children])
        for code in children:
            # Quest groups can hold additional sets of time-limited missions.
            if activities[code].get('activity_template') == 4:
                for child in activities[code].get('sub_activity_list') or []:
                    if activities.get(child, {}).get('activity_template') == 4:
                        sources[child] = None
        tasks = [task for code in sources for task in missions[code]]
        links = [_chapter(c) for c in direct]
        kind = ('Main story' if any(label.startswith('Chapter ') for label in links)
                else 'Event story' if scenes else 'Activity')
        group = themes.get(theme) or f'Theme {theme}'
        version = re.search(r'\b(?:[vV](?:ersion)?\s*)?(\d\.\d{1,2})\b', original)
        banner = next(iter(banners.get(theme, [])), None)
        result.append(dict(id=str(aid), title=title, original=original if original != title else '',
                           group=group, theme=str(theme), kind=kind, version=version[1] if version else '',
                           cover=images[0] if images else banner, images=images,
                           detail=next((x['detail'] for x in scenes if x['detail']), ''),
                           scenes=scenes, chapters=links, stages=levels, missions=tasks, rewards=rewards,
                           parents=list(map(str, parents[aid])),
                           children=[dict(id=str(c), title=activity_title(c)) for c in children if activity_title(c)]))
    # Theme numbers are identifiers, not dates. Keep split chapters and reruns distinct.
    result.sort(key=lambda r: (r['kind'] != 'Event story', not r['chapters'], not r['cover'],
                               -int(r['theme']), -len(r['scenes']), int(r['id'])))
    return result


def build(inv):
    if hasattr(inv, '_events'):
        return inv._events
    key = inv.paths.get('scripts64') or inv.paths.get('scripts32')
    if not key:
        return []
    try:
        files = _script_files(inv.asset_path(key))
        translations = load_text(inv) or load_text(inv, 'zh_cn')

        def text(value):
            return _RICH_TEXT.sub('', resolve_text(value, translations)).replace('\\n', '\n').strip()

        result = _activities(inv, files, text)
    except _READ_ERRORS as error:
        warnings.warn(f'Cannot read activity tables: {error}', RuntimeWarning)
        result = []
    inv._events = result
    return result
