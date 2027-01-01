"""Build the local media index and export selected resources without touching source files."""
import json
from pathlib import PurePosixPath
import re
import struct
from tempfile import SpooledTemporaryFile
from zipfile import ZipFile, ZIP_STORED

import materials
import artwork
import gallery
import audio_media
import movie_media
import stickers
from cutscene_export import source_kind
from game_names import game_names
from inventory import ROOT, CACHE


def read_table(name, fallback):
    path = ROOT / 'data' / (name + '.json')
    return json.loads(path.read_text('utf-8-sig')) if path.exists() else fallback


def safe_name(label):
    label = re.sub(r'[^\w. -]+', '_', str(label), flags=re.ASCII).strip(' .')[:112]
    if not label or re.match(r'^(CON|PRN|AUX|NUL|COM\d|LPT\d)(\.|$)', label, re.I):
        label = 'AG_' + label
    return label


def media_type(p, meta):
    if p.lower().endswith('.usm'):
        return 'video'
    if p.lower().endswith(('.acb', '.awb')):
        return 'audio'
    if p.startswith('comsingle/textureconfig/illustratedhandbook/collect_s/'):
        return 'preview'
    if p.startswith('comsingle/textureconfig/background/'):
        return 'cg' if meta.get('group') == 'cg' else 'bg'
    if p.startswith(('comsingle/textureconfig/story/character/', 'textureconfig/story/storyexpression/')):
        return 'expression' if re.search(r'_split_\d+_\d+|storyexpression/',p) else 'sprite'
    if p.startswith(('comsingle/textureconfig/loading/', 'comsingle/textureconfig/uistoryimages/')):
        return 'loading'
    if p.startswith(('comeffect/storytimeline/', 'storytimeline/', 'qwworld/storygraph/')):
        return 'timeline'
    if p.startswith('textureconfig/weaponservant/'):
        return 'functorArt'
    if p.startswith(('textureconfig/character/portrait', 'textureconfig/character/administrators/', 'textureconfig/skintrial/')):
        return 'art'
    if p.startswith('textureconfig/character/'):
        return 'avatar'
    if p.startswith(('textureconfig/chat/chatsticker/', 'i18nimg/chat/chatsticker/', 'textureconfig/sticker/', 'dynamicsticker/')):
        return 'sticker'
    if p.startswith(('textureconfig/equip/', 'textures/equip/', 'textures/equipskillicon/')):
        return 'sigilArt'
    if p.startswith(('textureconfig/chapter/', 'textureconfig/stage_s/', 'textureconfig/illustratedhandbook/itemplot')):
        return 'stage'
    if p.startswith(('textureconfig/item_', 'textureconfig/prizeitem/', 'textureconfig/polyhedronitem/')):
        return 'item'
    if p.startswith(('texturebg/activity', 'textureconfig/activity', 'texturebg/summer', 'texturebg/sandplay')):
        return 'event'
    if p.startswith(('texturebg/', 'textureconfig/backgroundquad/')):
        return 'uiBG'
    if p.startswith(('textureconfig/', 'textures/', 'i18nimg/')):
        return 'ui'
    return ''


def prettify(value):
    return re.sub(r'\s+', ' ', re.sub(r'[_$-]', ' ', value)).strip().title()


def portrait_keys(inv):
    portraits = {}
    priority = ('portrait', 'portraitdlc', 'icon', 'mediumicon', 'littleicon')
    for folder in reversed(priority):
        prefix = 'textureconfig/character/' + folder + '/'
        for p,k in inv.paths.items():
            if p.startswith(prefix) and inv.entries[k].get('complete'):
                match = re.fullmatch(r'(\d{4,6})(?:\$naive|_character)?\.ys',p[len(prefix):])
                if match:
                    portraits[match[1]] = k
    return portraits


def search_scripts(inv, phrase):
    """Keep the original dialogue on this machine and return only matches."""
    from story_index import _archive, story_words
    phrase = phrase.strip().casefold()
    if not phrase or len(phrase)>180:
        raise ValueError('Enter up to 180 characters')
    index = _archive(inv)
    if not index:
        return []
    words = story_words(inv)
    matches = []
    for ident,ranges in index['lines'].items():
        for line in (n for a,b in ranges for n in range(a,b+1)):
            zh, _, _, en = words.get(line, ('', '', '', ''))
            text = zh if phrase in zh.casefold() else en or zh
            if phrase in str(line) or phrase in text.casefold():
                matches.append(dict(id=ident, line=str(line), snippet=text[:180]))
                break
    return matches


def build(inv):
    from story_index import _archive, story_links, tip_records, story_catalog
    links = story_links(inv)
    local = game_names(inv)
    animations = stickers.index(inv)
    frames = {frame for row in animations.values() for frame in row['frameKeys']}
    # Localized prefabs can point to exactly the same artwork and timing.
    unique = {}
    for key, row in animations.items():
        signature = tuple(row['frameKeys']), tuple(row['delays'])
        if signature not in unique or inv.names[key].endswith('@en.ys'):
            unique[signature] = key
    playable = set(unique.values())
    names = read_table('heroes', {})
    names.update(local['heroes'])
    profiles = read_table('profiles', {})
    outfits = {k:v for h in profiles.values() for k,v in h.get('skins',{}).items()}
    outfits.update(local['skins'])
    reference, by_path = {}, {}
    sources = {
        'functors': ('textureconfig/weaponservant/portrait/', 'textureconfig/weaponservant/illuservant/',
                     'textureconfig/weaponservant/icon438x238/', 'textureconfig/weaponservant/icon/'),
        'sigils': ('textureconfig/equip/icon_l/', 'textures/equip/portrait/', 'textureconfig/equip/icon_s/', 'textures/equip/icon/')
    }
    for kind, folders in sources.items():
        reference[kind] = []
        for record in read_table(kind, []):
            record['name'] = local[kind].get(str(record['id']), record['name'])
            # The cache can grow between refreshes. Use the full numeric ID, including
            # optional alternate artwork, and keep the high-resolution version first.
            paths = [folder+str(record['id'])+suffix for folder in folders for suffix in ('.ys','$naive.ys')]
            paths = list(dict.fromkeys(paths+record.get('images',[])))
            images = [inv.paths[p] for p in paths if p in inv.paths and inv.entries[inv.paths[p]].get('complete')
                      and inv.entries[inv.paths[p]].get('counts',{}).get('28') == 1]
            reference[kind].append({**record, 'images':images, 'id':str(record['id']),
                                    'original': local['originals'][kind].get(str(record['id']), '')})
            for p in paths:
                if p:
                    by_path[p] = record
    portraits = portrait_keys(inv)
    rows = []
    all_paths = inv.paths | getattr(inv, 'art_paths', {})
    for path, key in sorted(all_paths.items()):
        meta = links.get(path, {})
        kind = media_type(path, meta)
        if not kind:
            continue
        remote = path not in inv.paths
        entry = {} if remote else inv.entries[key]
        file = PurePosixPath(path)
        fields = {}
        ref = by_path.get(path,{})
        hero = str(ref.get('hero') or meta.get('hero') or '')
        title = ref.get('name') or meta.get('title') or ''
        series = meta.get('series','')
        chapter = str(meta.get('chapter') or '')
        app = ''
        if kind == 'audio':
            wave = file.suffix.lower() == '.awb'
            if entry.get('format') != ('41465332' if wave else '40555446'):
                continue
            # Only group banks whose streaming header actually matches the AWB.
            if wave:
                sheet = inv.paths.get(str(file.with_suffix('.acb')))
                if sheet and audio_media.linked_awb(inv, sheet) == key:
                    continue
            else:
                if waves := audio_media.linked_awb(inv, key):
                    fields['awbKey'] = waves
            prefix=file.stem.split('_')[0]
            series={'c':'Characters', 'e':'Enemies', 'se':'Sound effects', 'cooperate':'Team attacks',
                    'ui':'Interface', 'common':'Shared', 'env':'Environments',
                    'minigame':'Minigames','warchess':'War Chess','bgm':'Music','vo':'Voices',
                    'story':'Story','rogue':'Roguelike'}.get(prefix, 'Other sounds')
            if path.startswith('Voice/en/'):
                series='Story voices · EN' if prefix=='story' else 'Character voices · EN'
                if m := re.fullmatch(r'vo_(?:sys|bat)_(1\d{3})', file.stem):
                    hero=m[1]
                    fields['cover']=portraits.get(hero)
                    title=names.get(hero, hero)+' · '+file.stem
            if prefix in ('c','cooperate') or file.stem.startswith('se_story_side_'):
                people=[a[:4] for a in file.stem.split('_') if len(a) in (4,6) and a[:4] in names]
                if people:
                    hero=people[0]
                    fields['people']=people
                    fields['cover']=portraits.get(hero)
                    title=' + '.join(names[code].split(' · ')[0] for code in people)+' · '+file.stem
        elif kind == 'video':
            if entry.get('format') != '43524944':
                continue
            fields = movie_media.info(inv.asset_path(key))
            fields['sourceKind'] = source_kind(inv, key)
            title = local['stories'].get(meta.get('storyId'), title)
            app = movie_media.appearance(path)
            series = series or {'story':'Story', 'draw':'Modifier scans', 'dlc':'Outfits', 'activity':'Events',
                               'pool':'Banners','login':'Login','function':'System'}.get(file.parent.name,prettify(file.parent.name))
        elif remote:
            fields['onDemand'] = True
        elif not entry.get('complete'):
            continue
        elif kind == 'timeline':
            fields['clips'] = entry['counts'].get('74',0)
            series = series or prettify(file.parent.name)
            if file.parent.name in ('charaction', 'win'):
                series='Victory poses' if file.parent.name=='win' else 'Character actions'
                if m := re.match(r'^(?:story)?(1\d{3}(?:\d{2})?)(?!\d)',file.stem):
                    app=m[1]
        elif kind == 'sticker' and key in animations:
            if key not in playable:
                continue
            fields = animations[key].copy()
            hero = fields.get('hero', '')
            icon = path.split('@')[0].removesuffix('.ys')
            title = local['stickers'].get(icon) or file.stem.split('@')[0]
            series = 'Animated'
        elif entry['counts'].get('28') != 1:
            continue  # Multi-image model and skill atlases have a separate object browser.
        elif kind == 'sticker':
            if key in frames:
                continue  # Individual frames are accessible from the animation.
            if '/chatsticker/' in path:
                title = local['stickers'].get(file.stem.split('@')[0], '')
            series = 'Still'
        elif kind in ('art','avatar','sprite','expression'):
            match = re.match(r'^(?:story_)?(1\d{3}(?:\d{2})?)(?!\d)',file.stem)
            if match:
                app = match[1]
        if app and app[:4] in names:
            hero = app[:4]
            fields['appearance'] = app
        if kind in ('video','timeline') and hero:
            fields['cover'] = portraits.get(app) or portraits.get(hero)
        if kind in ('cg','bg') and (prefix:=re.match('[a-z]+',file.stem)):
            fields['collection'] = prefix[0].upper()
        if meta.get('preview') in inv.paths:
            preview = inv.paths[meta['preview']]
            if inv.entries[preview].get('complete') and inv.entries[preview]['counts'].get('28') == 1:
                fields['preview'] = preview
        if kind == 'preview' and meta.get('full') in all_paths:
            fields['full'] = all_paths[meta['full']]
        if not title:
            title = (names.get(hero,'').split(' · ')[0] if hero else '') or ''
            if kind in ('art','avatar','sprite','expression','video') and title:
                extra = outfits.get(app,'') if len(app)>4 else ''
                if kind in ('sprite','expression','video') and not (kind=='sprite' and extra):
                    extra = file.stem.replace('story_','').replace(app+'_','') if app else file.stem
                title += ' · '+extra if extra and extra != app else ''
            else:
                title = file.stem.upper() if kind in ('bg','cg','preview') else prettify(file.stem)
        if not series:
            series = prettify(file.parent.name if kind != 'event' else path.split('/')[1])
        if hero:
            fields['hero'] = hero
        if chapter and not meta.get('chapters'):
            fields['chapter'] = chapter
        if meta.get('scene'):
            fields['scene'] = str(meta['scene'])
        for field in ('stories','storyId','pictureId','order','chapters','stages','summary','activity'):
            if meta.get(field):
                fields[field] = meta[field]
        size, stamp = (inv.art_sizes[key], 0) if remote else entry['stamp']
        rows.append(dict(key=key, path=path, kind=kind, title=title, series=series, size=size,
                         date=stamp//1_000_000, **fields))
    index = _archive(inv)
    chapters = {}
    for label, item in index.get('chapters', {}).items():
        cover = next((inv.paths[p] for p in item['covers'] if p in inv.paths
                      and inv.entries[inv.paths[p]].get('counts', {}).get('28') == 1
                      and inv.entries[inv.paths[p]].get('complete')), None)
        name = local['chapters'].get(item['id'], item['title'])
        chapters[label] = {**{k:v for k,v in item.items() if k != 'covers'}, 'title':name, 'cover':cover}
    scripts = [{**s, 'title': local['stories'].get(s['id'], s['title'])} for s in story_catalog(inv)]
    return dict(media=rows, tips=tip_records(inv), scripts=scripts, chapters=chapters, gallery=gallery.build(inv),
                stages=index.get('stages', {}), **reference)


def timeline(lib, key):
    """Export embedded clips alone, preserving their signed Unity object identifiers."""
    import clips
    path = lib.inv.names.get(key, '')
    if media_type(path, {}) != 'timeline' or lib.inv.paths.get(path) != key:
        raise KeyError('Unknown timeline')
    result = dict(path=path, key=key, clips=[], errors=[])
    for item in lib.contents(key):
        if item['type'] != 'AnimationClip':
            continue
        ref = key + '/' + item['id']
        try:
            data = clips.timeline_clip(lib.obj(ref, 'AnimationClip'))
            json.dumps(data, allow_nan=False)
            result['clips'].append(dict(id=item['id'], path=item['path'], **data))
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, struct.error) as error:
            result['errors'].append(dict(id=item['id'], error=str(error)))
    if not result['clips']:
        raise ValueError('This timeline contains no readable embedded clips.')
    return result


def art_library(lib, key):
    """Keep downloads separate from the installed inventory and Unity LRU."""
    if key not in getattr(lib.inv, 'art_sizes', {}):
        return lib
    from models import Library
    from types import SimpleNamespace
    path = artwork.ensure(lib.inv, key)
    return Library(SimpleNamespace(entries={key: lib.inv.art_ready[key]}, file=lambda k: path, cabs={}))


def single_texture(lib, key):
    if lib.inv.entries[key].get('counts',{}).get('28') != 1:
        raise KeyError('Expected a single image')
    return next(obj for obj in lib.bundle(key).objects.values() if obj.type.name == 'Texture2D')


def picture(lib, key, preview=False):
    """Serve the original dimensions. Cache small previews only in the reader LRU."""
    lib = art_library(lib, key)
    obj = single_texture(lib, key)
    if preview:
        return lib.texture(f'{key}/{obj.path_id}', 440)
    return materials.encode(obj, 8192)


def resolve_download(lib, token):
    """Tokens are local keys or object references, never filesystem paths."""
    match = re.fullmatch(r'(image|original|sticker|jpeg|texture(?:-jpeg)?|sprite(?:-jpeg)?)/([0-9a-f]{32})(?:/(-?\d{1,20}))?',token)
    if not match:
        raise ValueError('Invalid download ID')
    kind,key,number = match.groups()
    inv = lib.inv
    if key in getattr(inv, 'art_sizes', {}):
        if kind == 'original' and not number:
            return safe_name(PurePosixPath(inv.names[key]).stem)+'.ys', artwork.ensure(inv, key)
        if kind not in ('image','jpeg') or number:
            raise KeyError('Invalid image download')
        lib = art_library(lib, key)
    entry = lib.inv.entries[key]
    path = inv.names.get(key,'')
    stem = PurePosixPath(path).stem or key
    if kind == 'original' and not number:
        if path.lower().endswith('.awb') and entry.get('format') == '41465332':
            return safe_name(stem)+'.awb',inv.asset_path(key)
        if path.lower().endswith('.acb') and entry.get('format') == '40555446':
            return safe_name(stem)+'.acb',inv.asset_path(key)
        if path.lower().endswith('.usm') and entry.get('format') == '43524944':
            return safe_name(stem)+'.usm',inv.asset_path(key)
        if not entry.get('complete'):
            raise KeyError('Original unavailable')
        return safe_name(stem)+'.ys',inv.file(key)
    if kind == 'sticker' and not number:
        return safe_name(stem)+'.webp', stickers.webp(lib, key)
    if kind == 'image' and not number:
        return safe_name(stem)+'.png',picture(lib,key)
    if kind in ('jpeg', 'texture-jpeg', 'sprite-jpeg'):
        from io import BytesIO
        from PIL import Image

        if kind == 'jpeg' and number is None:
            obj = single_texture(lib, key)
        elif kind != 'jpeg' and number is not None:
            obj = lib.obj(f'{key}/{number}', 'Sprite' if kind == 'sprite-jpeg' else 'Texture2D')
            stem = obj.peek_name() or stem
        else:
            raise ValueError('Invalid object reference')
        asset = obj.read()
        if kind != 'sprite-jpeg':
            if min(asset.m_Width, asset.m_Height) < 1 or asset.m_Width * asset.m_Height > 8192**2:
                raise ValueError('Invalid or oversized texture')
        # UnityPy resolves packed sprites. Composite the original pixels directly,
        # without an intermediate PNG encode or any resizing.
        image = asset.image
        if image.mode != 'RGB':
            rgba = image if image.mode == 'RGBA' else image.convert('RGBA')
            image = Image.new('RGB', rgba.size, (245, 245, 245))
            image.paste(rgba, mask=rgba.getchannel('A'))
        data = BytesIO()
        image.save(data, format='JPEG', quality=95, subsampling=0)
        return safe_name(stem)+'.jpg', data.getvalue()
    if kind == 'texture' and number:
        obj = lib.obj(f'{key}/{number}', 'Texture2D')
        return safe_name(obj.peek_name() or stem)+'.png', materials.encode(obj,8192)
    if kind == 'sprite' and number:
        import related
        obj = lib.obj(f'{key}/{number}', 'Sprite')
        return safe_name(obj.peek_name() or stem)+'.png',related.icon_png(lib,f'{key}/{number}')
    raise ValueError('Invalid object reference')


def write_selection(lib, selection, lock=None):
    if not isinstance(selection,list) or not 1 <= len(selection) <= 64:
        raise ValueError('Choose between 1 and 64 items per ZIP.')
    from contextlib import nullcontext
    import media_cache
    archive = SpooledTemporaryFile(max_size=16 << 20,dir=CACHE)
    try:
        with ZipFile(archive,mode='w',compression=ZIP_STORED) as output:
            seen = set()
            report = []

            def add(name, body, label):
                suffix = PurePosixPath(name).suffix
                stem = safe_name(label or PurePosixPath(name).stem)
                name = stem + suffix
                i = 1
                while name.lower() in seen:
                    i += 1
                    name = f'{stem}_{i}{suffix}'
                seen.add(name.lower())
                size = len(body) if isinstance(body,bytes) else body.stat().st_size
                if archive.tell()+size > 384 << 20:
                    raise ValueError('This ZIP exceeds 384 MB. Select fewer items or download files individually.')
                if isinstance(body,bytes):
                    output.writestr(name,body)
                else:
                    output.write(body,name)
                return name

            for item in selection:
                if not isinstance(item,dict) or not isinstance(item.get('id'),str):
                    raise ValueError('Invalid selection')
                token, label = item['id'], item.get('label')
                media = re.fullmatch(r'(movie|bank|timeline)/([0-9a-f]{32})', token)
                if not media:
                    with lock or nullcontext():
                        name, body = resolve_download(lib, token)
                    add(name, body, label)
                    continue
                kind, key = media.groups()
                try:
                    if kind == 'movie':
                        name = add('movie.mp4', media_cache.movie(lib.inv, key), label)
                        report.append(dict(id=token, file=name))
                    elif kind == 'timeline':
                        data = json.dumps(timeline(lib, key), ensure_ascii=False, allow_nan=False).encode()
                        name = add('timeline.json', data, label)
                        report.append(dict(id=token, file=name))
                    else:
                        tracks, fields = audio_media._tracks(lib.inv, key)
                        if not tracks:
                            raise ValueError(fields.get('audioError', 'No audio tracks.'))
                        for index, track in enumerate(tracks):
                            entry = dict(id=f'{token}/{index}')
                            try:
                                body = media_cache.sound(lib.inv, key, index)
                                name = add('audio.wav', body, f'{label or key}-{index:04d}-{track.metadata["name"]}')
                                entry['file'] = name
                            except (ValueError, KeyError, OSError) as exc:
                                entry['error'] = str(exc)
                            report.append(entry)
                except (ValueError, KeyError, OSError) as exc:
                    report.append(dict(id=token, error=str(exc)))
            if report:
                output.writestr('media-report.json', json.dumps(report, ensure_ascii=False, indent=2))
        archive.seek(0)
        return archive
    except BaseException:
        archive.close()
        raise
