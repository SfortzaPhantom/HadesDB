"""Write the static Hades data tree. Each invocation can resume a previous export."""
import argparse
from collections import Counter
from functools import lru_cache
import errno
from itertools import islice
import json
from pathlib import Path
import re
import shutil
import struct
import sys
from tempfile import NamedTemporaryFile

import archive
import artwork
import audio_media
import gallery
import events
import catalog
import cri_keys
from cutscene_export import convert_movie, movie_source
from inventory import CACHE, Inventory
import materials
from models import Library
import related
import stickers
from story_index import story_lines


READ_ERRORS = (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError,
               StopIteration, struct.error, NotImplementedError, OverflowError)


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def hero_data(lib, code):
    return dict(icons=related.icons(lib, code), related=related.related(lib.inv, code))


def scripts(inv, media, limit=None):
    for script in islice(media['scripts'], limit):
        ident = str(script['id'])
        if not ident.isdecimal():
            raise ValueError('Invalid story ID')
        yield ident, story_lines(inv, ident)


def searchable(lines):
    return [[str(line['id']), '\n'.join(filter(None, (line.get('en'), line.get('zh'))))] for line in lines]


def movie_keys(inv):
    return (key for path, key in sorted(inv.paths.items()) if path.lower().endswith('.usm')
            and inv.entries[key].get('format') == '43524944')


@lru_cache(maxsize=1024)
def _verified(path, size, stamp):
    """Do not list truncated, foreign or empty MP4s left in the publish directory."""
    import av
    try:
        with av.open(path, options={'format_whitelist': 'mov,mp4,m4a,3gp,3g2,mj2'}) as media:
            video = media.streams.video[0]
            if video.cctx.name != 'h264' or not video.frames:
                return False
            video.cctx.thread_count = 2
            count = 0
            for frame in media.decode():
                if frame.is_corrupt:
                    return False
                count += isinstance(frame, av.VideoFrame)
            return count == video.frames
    except (av.error.FFmpegError, OSError, IndexError, ValueError):
        return False


def verified_movie(path, root):
    if path.is_file() and path.resolve().is_relative_to(root):
        stat = path.stat()
        return bool(stat.st_size and _verified(path, stat.st_size, stat.st_mtime_ns))
    return False


def available_movies(inv, output):
    folder = output / 'api/movie'
    return sorted(key for key in movie_keys(inv) if verified_movie(folder / (key + '.mp4'), output))


def bank_keys(media):
    return (row['key'] for row in media['media'] if row['kind'] == 'audio'
            or row['kind'] == 'video' and row.get('audioTracks'))


class Export:
    def __init__(self, inv, args):
        self.inv = inv
        self.lib = Library(inv)
        self.args = args
        self.output = args.output.resolve()
        if self.output.is_relative_to(inv.base):
            raise ValueError('Choose an output directory outside the game cache.')
        self.output.mkdir(parents=True, exist_ok=True)
        self.stats = Counter()
        self.errors = Counter()
        self.keys = set(args.key)
        unknown = self.keys.difference(inv.entries, inv.art_sizes)
        if unknown:
            raise ValueError(f'Unknown cache keys: {", ".join(sorted(unknown))}')
        self.check_space(0)

    def select(self, values):
        return islice((key for key in values if not self.keys or key in self.keys), self.args.limit)

    def existing(self, target, source=None):
        if self.args.force or not target.is_file():
            return False
        stat = target.stat()
        if not stat.st_size or source and source.stat().st_mtime_ns > stat.st_mtime_ns:
            return False
        self.stats['reused'] += 1
        return True

    def check_space(self, size):
        if shutil.disk_usage(self.output).free < size + (self.args.reserve_mb << 20):
            raise SystemExit('Free space reserve reached. Move the output or free space and resume.')

    def write(self, target, data):
        """Publish only complete files. A cancelled run never replaces an existing asset."""
        size = len(data) if isinstance(data, bytes) else data.seek(0, 2)
        self.check_space(size)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = NamedTemporaryFile(dir=target.parent, suffix='.part', delete=False)
        try:
            with temp:
                if isinstance(data, bytes):
                    temp.write(data)
                else:
                    data.seek(0)
                    shutil.copyfileobj(data, temp, length=1 << 20)
                if temp.tell() != size:
                    raise OSError('File size changed during export')
            Path(temp.name).replace(target)
        finally:
            Path(temp.name).unlink(missing_ok=True)
        self.stats['written'] += 1
        self.stats['bytes'] += size
        if self.stats['written'] % 500 == 0:
            print(dict(self.stats), flush=True)

    def metadata(self, name, value):
        self.write(self.output / 'api' / (name + '.json'), encode(value))

    def failure(self, kind, key, error):
        if isinstance(error, OSError) and error.errno == errno.ENOSPC:
            raise error
        self.errors[kind] += 1
        if self.errors[kind] <= 5:
            print(f'{kind} {key}: {error}', file=sys.stderr, flush=True)

    def asset(self, name, producer, *args):
        target = self.output / 'api' / name
        if self.existing(target):
            return
        try:
            data = producer(*args)
            if not isinstance(data, bytes):
                data = encode(data)
        except READ_ERRORS as error:
            self.failure(name.split('/')[0], name, error)
            return
        self.write(target, data)

    def index(self, groups, media):
        self.metadata('catalog', groups)
        self.metadata('profiles', catalog.profiles(self.inv))
        self.metadata('archive', media)
        self.metadata('events', events.build(self.inv))
        self.metadata('files', catalog.files(self.inv))
        previews = []
        for path in sorted((CACHE / 'portraits').glob('*.webp')):
            if path.stem not in self.inv.entries:
                continue
            target = self.output / 'portraits' / path.name
            if not self.existing(target, path):
                with path.open('rb') as source:
                    self.write(target, source)
            previews.append(path.stem)
        self.metadata('previews', previews)
        self.movie_list()
        self.banks(media, render=False)
        heroes = (entry['code'] for entry in groups['entries'] if entry['kind'] == 'hero')
        for code in islice(heroes, self.args.limit):
            data = hero_data(self.lib, code)
            self.metadata('hero/' + code, data)
            for icon in data['icons']:
                self.asset('icon/' + icon['id'] + '.png', related.icon_png, self.lib, icon['id'])
        search = {}
        for ident, lines in scripts(self.inv, media, self.args.limit):
            self.metadata('script/' + ident, lines)
            search[ident] = searchable(lines)
        self.metadata('script-search', search)

    def pictures(self, groups, media):
        pictures = dict.fromkeys(gallery.picture_keys(media.get('gallery', {})))
        pictures.update(dict.fromkeys(events.picture_keys(events.build(self.inv))))
        animated = {}
        for row in media['media']:
            if row.get('animated'):
                animated[row['key']] = row['frameKeys']
            elif row['kind'] not in ('timeline', 'video', 'audio'):
                pictures[row['key']] = None
            for field in ('cover', 'full', 'preview'):
                if row.get(field):
                    pictures[row[field]] = None
        for item in media['chapters'].values():
            if item.get('cover'):
                pictures[item['cover']] = None
        for table in ('functors', 'sigils'):
            for row in media[table]:
                pictures.update(dict.fromkeys(row['images']))
        if groups.get('banner'):
            pictures[groups['banner']] = None
        selected = dict.fromkeys(self.select(pictures))
        for key in self.select(animated):
            self.asset(f'sticker/{key}.webp', stickers.webp, self.lib, key)
            selected.update(dict.fromkeys(animated[key]))
        for key in selected:
            self.asset(f'picture/{key}.png', archive.picture, self.lib, key)
            self.asset(f'preview/{key}.png', archive.picture, self.lib, key, True)

    def texture(self, ref):
        if not re.fullmatch(r'[0-9a-f]{32}/-?\d{1,20}', ref):
            raise ValueError('Invalid texture reference')
        # A long export should release each full-size image after it reaches disk.
        self.asset(f'texture/{ref}.png', lambda: materials.encode(self.lib.obj(ref, 'Texture2D'), 8192))

    def models(self, groups):
        entries = sorted(groups['entries'], key=lambda entry: entry['kind'] != 'hero')
        keys = (v['key'] for entry in entries for v in entry['variants'])
        for key in self.select(dict.fromkeys(keys)):
            path = self.output / f'api/model/{key}.bin'
            try:
                # The header lists dependencies. A resumed run can fill gaps without
                # rebuilding the mesh or reopening a rig whose clips are complete.
                if self.existing(path):
                    with path.open('rb') as file:
                        size = int.from_bytes(file.read(4), 'little')
                        if not 0 < size <= 64 << 20:
                            raise ValueError('Bad model header. Rebuild with --force.')
                        data = json.loads(file.read(size))
                else:
                    body = self.lib.model(key)
                    size = int.from_bytes(body[:4], 'little')
                    data = json.loads(body[4:4+size])
                    self.write(path, body)
                    del body
                for material in data['materials']:
                    for item in material['maps']:
                        self.texture(item['texture'])
                for clip in islice(data['clips'], self.args.limit):
                    ref = clip['id']
                    if not re.fullmatch(r'[0-9a-f]{32}/-?\d{1,20}', ref):
                        raise ValueError('Invalid animation reference')
                    self.asset(f'clip/{key}/{ref}.json', self.lib.animation, key, ref, False)
            except READ_ERRORS as error:
                self.failure('model', key, error)

    def files(self):
        keys = (row['key'] for row in catalog.files(self.inv) if self.inv.entries[row['key']].get('complete'))
        for key in self.select(keys):
            target = self.output / f'api/contents/{key}.json'
            try:
                if self.existing(target):
                    items = json.loads(target.read_bytes())
                else:
                    items = self.lib.contents(key)
                    self.metadata('contents/' + key, items)
                if (archive.media_type(self.inv.names.get(key, ''), {}) == 'timeline'
                        and any(item['type'] == 'AnimationClip' for item in items)):
                    self.asset(f'timeline/{key}.json', archive.timeline, self.lib, key)
                for item in items:
                    number = str(int(item['id']))
                    if item['type'] == 'Mesh':
                        self.asset(f'model/{key}/{number}.bin', self.lib.raw, key, number)
                    elif item['type'] == 'Texture2D':
                        self.texture(f'{key}/{number}')
            except READ_ERRORS as error:
                self.failure('contents', key, error)

    def originals(self):
        if self.args.originals == 'skip':
            return
        keys = (key for path, key in sorted((self.inv.paths | self.inv.art_paths).items())
                if key in self.inv.art_sizes or self.inv.entries[key].get('complete') or archive.media_type(path, {}) in ('audio', 'video'))
        manifest = bytearray()
        for key in self.select(keys):
            try:
                _, source = archive.resolve_download(self.lib, 'original/' + key)
            except READ_ERRORS as error:
                self.failure('original', key, error)
                continue
            route = f'api/original/{key}.ys'
            size = source.stat().st_size
            if self.args.originals == 'copy':
                target = self.output / route
                if target.is_file() and target.stat().st_size == size and self.existing(target, source):
                    continue
                with source.open('rb') as stream:
                    self.write(target, stream)
            else:
                # Keep machine paths outside the public directory. Resolve source
                # relative to the selected PC cache / Windows StreamingAssets root.
                art = key in self.inv.art_sizes
                manifest.extend(encode(dict(source=source.name if art else self.inv.relative_source(key).as_posix(),
                                            root='art' if art else 'cache' if self.inv.source_root(key)==self.inv.base else 'StreamingAssets',
                                            target=route, size=size)) + b'\n')
        if self.args.originals == 'manifest':
            suffix = '.sample' if self.args.limit or self.keys else ''
            target = self.output.with_name(self.output.name + suffix + '.originals.jsonl')
            self.write(target, bytes(manifest))
            print(f'Originals upload list: {target}', flush=True)

    def movies(self):
        for key in self.select(movie_keys(self.inv)):
            source = movie_source(self.inv, key)
            target = self.output / f'api/movie/{key}.mp4'
            if self.existing(target, source) and verified_movie(target, self.output):
                continue
            try:
                with convert_movie(source, reserve_bytes=self.args.reserve_mb << 20) as stream:
                    self.write(target, stream)
            except READ_ERRORS as error:
                self.failure('movie', key, error)
        self.movie_list()

    def movie_list(self):
        self.metadata('movies', available_movies(self.inv, self.output))

    def banks(self, media, render):
        for key in self.select(bank_keys(media)):
            try:
                info = audio_media.info(self.inv, key)
            except READ_ERRORS as error:
                self.failure('bank', key, error)
                continue
            tracks = []
            for track in info.get('tracks', []):
                number = int(track['id'])
                target = self.output / f'api/audio/{key}/{number}.wav'
                if render and not track.get('error'):
                    try:
                        if not self.existing(target):
                            self.write(target, audio_media.convert_audio(self.inv, key, number))
                    except READ_ERRORS as error:
                        self.failure('audio', f'{key}/{number}', error)
                        tracks.append(dict(track, published=False))
                        continue
                elif render:
                    self.errors['audio'] += 1
                present = (not track.get('error') and target.is_file() and target.stat().st_size > 44
                           and target.resolve().is_relative_to(self.output))
                tracks.append(dict(track, published=present))
            self.metadata('bank/' + key, dict(info, tracks=tracks))

    def run(self):
        with cri_keys.installation(self.inv):
            return self._run()

    def _run(self):
        section = self.args.section
        groups = catalog.catalog(self.inv) if section in ('all', 'index', 'models', 'media') else None
        media = archive.build(self.inv) if section in ('all', 'index', 'media', 'audio') else None
        if section in ('all', 'index'):
            self.index(groups, media)
        if section in ('all', 'originals'):
            self.originals()
        if section in ('all', 'movies'):
            self.movies()
        if section in ('all', 'audio'):
            self.banks(media, render=True)
        if section in ('all', 'media'):
            self.pictures(groups, media)
        if section in ('all', 'models'):
            self.models(groups)
        if section in ('all', 'files'):
            self.files()
        print(encode(dict(stats=self.stats, unavailable=self.errors)).decode(), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--fetch-art', action='store_true', help='Include missing Global artwork from the selected manifest')
    parser.add_argument('--region', choices=('cn', 'global'), default='global')
    parser.add_argument('--section', choices=('all', 'index', 'media', 'models', 'files', 'movies', 'audio', 'originals'),
                        default='all')
    parser.add_argument('--originals', choices=('manifest', 'copy', 'skip'), default='manifest')
    parser.add_argument('--key', action='append', default=[], help='Filter heavy assets by cache key. Repeatable.')
    parser.add_argument('--limit', type=int, help='Smoke test with at most N entries in each category.')
    parser.add_argument('--force', action='store_true', help='Regenerate even previously exported assets.')
    parser.add_argument('--reserve-mb', type=int, default=2048, help='Stop before consuming this much free space.')
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1 or args.reserve_mb < 1:
        parser.error('Limit and disk reserve must be positive.')
    if any(not re.fullmatch('[a-f0-9]{32}', key) for key in args.key):
        parser.error('Use a 32-character lowercase cache key.')
    inv = Inventory(args.cache, region=args.region)
    if args.fetch_art:
        artwork.offer(inv)
    print(f'{inv.source} {inv.version}, {len(inv.entries)} files. Exporting {args.section}.', flush=True)
    Export(inv, args).run()


if __name__ == '__main__':
    main()
