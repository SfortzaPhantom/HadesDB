"""Local read-only server for Hades."""
import argparse
import gzip
import json
import mimetypes
import os
import re
import sys
import threading
import traceback
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from shutil import copyfileobj
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, unquote
from urllib.request import urlopen
from PIL import Image

from catalog import catalog, files, profiles
from inventory import CACHE, ROOT
from cdn_origin import byte_range
import audio_media
import converter
import media_cache
import cri_keys
import local_settings
import events
import stickers
from models import Library
import archive
import artwork
from video_export import Encoders


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def save_portrait(key, body):
    """Only store a single decoded thumbnail, never arbitrary uploaded bytes."""
    with Image.open(BytesIO(body), formats=['WEBP']) as image:
        if image.size != (384, 384) or getattr(image, 'is_animated', False):
            raise ValueError('Expected a 384 × 384 WebP thumbnail.')
        picture = image.convert('RGBA')
    if not picture.getbbox():
        raise ValueError('Empty thumbnail.')
    folder = CACHE / 'portraits'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (key + '.webp')
    with NamedTemporaryFile(dir=folder, suffix='.part', delete=False) as tmp:
        temporary = Path(tmp.name)
    try:
        with temporary.open('wb') as tmp:
            picture.save(tmp, format='WEBP', quality=92)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


class LocalServer(ThreadingHTTPServer):
    # A gallery can request dozens of portraits during a single frame.
    request_queue_size = 128
    media = None
    library = None
    problem = ''
    folder = ''
    first = True
    offline = False

    def install(self, inv, persist=False):
        if not self.offline:
            artwork.offer(inv)
        data = catalog(inv)
        # Build the complete snapshot before publishing it to the request handlers.
        index, bundles, metadata = encode(data), encode(files(inv)), encode(profiles(inv))
        library = Library(inv)
        if persist:
            local_settings.remember(inv.base)
        Library.texture.cache_clear()
        self.library = library
        self.portrait_keys = {g['variants'][0]['key'] for g in data['entries'] if g.get('hasRig') is not False}
        self.catalog, self.files, self.profiles = index, bundles, metadata
        self.folder = str(inv.base)
        self.first = False
        self.problem = ''
        self.media = self.events = None

    def configure(self, body):
        action = body.get('action')
        if action == 'detect':
            return dict(folder=local_settings.detect())
        if action == 'pick':
            if not self.picker.acquire(False):
                raise ValueError('Close the open folder dialog first.')
            try:
                return dict(folder=local_settings.choose())
            finally:
                self.picker.release()
        with self.lock:
            if action == 'connect':
                self.install(local_settings.open_global(body.get('folder')), persist=True)
            elif action == 'disconnect':
                local_settings.remember('')
                self.first = False
                self.folder = self.problem = ''
                self.library = self.media = self.events = self.catalog = self.files = self.profiles = None
                Library.texture.cache_clear()
            elif action != 'read':
                raise ValueError('Unknown settings action.')
            return dict(connected=self.library is not None, folder=self.folder,
                        first=self.first, error=self.problem)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = 30

    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Browsers close idle pooled connections while the handler awaits the next request.
            pass

    def attachment(self, file, name):
        size = file.seek(0, 2)
        file.seek(0)
        self.send_response(200)
        self.send_header('Content-Type', converter.FORMATS.get(name.rsplit('.',1)[-1],
                         'image/webp' if name.endswith('.webp') else
                         'image/jpeg' if name.endswith('.jpg') else
                         'image/png' if name.endswith('.png') else 'application/octet-stream'))
        self.send_header('Content-Disposition', f'attachment; filename="{name}"')
        self.send_header('Content-Length', str(size))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        copyfileobj(file,self.wfile,1024*256)

    def do_POST(self):
        port = self.server.server_port
        url = urlsplit(self.path)
        video = re.fullmatch(r'/api/render/(start|frame|finish|cancel)',url.path)
        movie = re.fullmatch(r'/api/movie/([a-f0-9]{32})', url.path)
        portrait = re.fullmatch(r'/api/portraits/([a-f0-9]{32})', url.path)
        upload = re.fullmatch(r'/api/import/([a-f0-9]{32})/(movie|\d{1,6})/([a-z0-9]{2,5})', url.path)
        convert = re.fullmatch(r'/api/convert/(file|bank)/(wav|flac|mp3|mp4)', url.path)
        bank = re.fullmatch(r'/api/convert/bank/([a-f0-9]{32})/(wav|flac|mp3)', url.path)
        hosts = (f'127.0.0.1:{port}', f'localhost:{port}')
        if ((not any((video, movie, upload, convert, bank, portrait)) and self.path not in ('/api/refresh', '/api/zip', '/api/settings')) or self.headers.get('Host') not in hosts
                or self.headers.get('X-AG-Local') != '1' or self.headers.get('Origin') not in
                {f'http://{h}' for h in hosts}):
            self.close_connection = True
            return self.send(b'Forbidden', 'text/plain', 403)
        try:
            length = int(self.headers.get('Content-Length',0))
            if bank:
                self.close_connection = True
                if length or self.headers.get('Transfer-Encoding') or not self.server.library:
                    raise ValueError('Choose an indexed sound bank.')
                with converter.game_bank(self.server.library.inv, bank[1], bank[2]) as output:
                    return self.attachment(output, 'Hades-bank.zip')
            if convert and not self.headers.get('Transfer-Encoding'):
                self.close_connection = True
                companion = int(self.headers.get('X-AG-AWB-Size', '0'))
                track = int(self.headers.get('X-AG-Track', '0'))
                filename = unquote(self.headers.get('X-AG-Name', '')[:768])
                inv = self.server.library.inv if self.server.library else None
                with cri_keys.installation(inv), converter.convert(self.rfile, length, convert[2], bank=convert[1]=='bank',
                                       companion_size=companion, track=track,
                                       inv=inv, filename=filename) as (output, ext):
                    return self.attachment(output, 'Hades.' + ext)
            if upload and not self.headers.get('Transfer-Encoding'):
                self.close_connection = True
                track = None if upload[2]=='movie' else int(upload[2])
                with self.server.lock:
                    result = audio_media.import_media(self.server.library.inv, upload[1], track,
                                                      upload[3], self.rfile, length)
                    self.server.media = None
                return self.send(encode(result), 'application/json')
            limit = 32 << 20 if video and video[1]=='frame' else 512 << 10 if portrait else 32 << 10
            if not 0 <= length <= limit or self.headers.get('Transfer-Encoding'):
                self.close_connection = True
                return self.send(b'Invalid length','text/plain',413)
            body = self.rfile.read(length)
            if self.path == '/api/settings':
                return self.send(encode(self.server.configure(json.loads(body))), 'application/json')
            if portrait:
                with self.server.lock:
                    if not self.server.library or portrait[1] not in self.server.portrait_keys:
                        raise ValueError('Unknown model thumbnail.')
                    save_portrait(portrait[1], body)
                return self.send(b'{}', 'application/json')
            if movie:
                inv = self.server.library.inv
                name = archive.safe_name(inv.names[movie[1]].rsplit('/', 1)[-1][:-4])
                with media_cache.movie(inv, movie[1]).open('rb') as stream:
                    return self.attachment(stream, name+'.mp4')
            if video:
                result = self.server.encoders.route(video[1],parse_qs(url.query),body)
                if video[1]=='finish':
                    with result:
                        return self.attachment(result,'Hades-render.mp4')
                return self.send(encode(result),'application/json')
            if self.path == '/api/zip':
                with self.server.lock:
                    library = self.server.library
                stream = archive.write_selection(library,json.loads(body),self.server.lock)
                with stream:
                    return self.attachment(stream,'Hades.zip')
            with self.server.lock:
                inv = local_settings.open_global(self.server.folder)
                self.server.install(inv)
            self.send(b'{}', 'application/json')
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except Exception as exc:
            self.send(encode(dict(error=str(exc))), 'application/json', 422)

    def log_message(self, fmt, *args):
        if len(args) > 1 and not str(args[1]).startswith('2'):
            super().log_message(fmt, *args)

    def send(self, data, mime, status=200, ttl=0):
        zipped = mime.startswith('application/json') and len(data)>4096 and 'gzip' in self.headers.get('Accept-Encoding','')
        if zipped:
            data = gzip.compress(data, compresslevel=2)
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; object-src 'none'; frame-ancestors 'none'")
        self.send_header('Cache-Control', f'private, max-age={ttl}' if ttl else 'no-store')
        if zipped:
            self.send_header("Content-Encoding","gzip")
            self.send_header('Vary', 'Accept-Encoding')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def do_HEAD(self):
        if self.path.startswith(('/api/audio/', '/api/movie/', '/api/bank/')):
            return self.do_GET()
        self.send(b'', 'text/plain', 405)

    def sound(self, wav):
        size = len(wav)
        header = self.headers.get('Range')
        try:
            start, end = byte_range(header, size)
        except ValueError:
            self.send_response(416)
            self.send_header('Content-Range', f'bytes */{size}')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        self.send_response(206 if header else 200)
        self.send_header('Content-Type', 'audio/wav')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Length', str(end-start))
        if header:
            self.send_header('Content-Range', f'bytes {start}-{end-1}/{size}')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(memoryview(wav)[start:end])

    def media_file(self, path, mime):
        """Stream a completed conversion with byte ranges for browser seeking."""
        with path.open('rb') as file:
            size = file.seek(0, 2)
            header = self.headers.get('Range')
            try:
                start, end = byte_range(header, size)
            except ValueError:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            self.send_response(206 if header else 200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(end-start))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Cache-Control', 'private, no-store')
            self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
            if header:
                self.send_header('Content-Range', f'bytes {start}-{end-1}/{size}')
            self.end_headers()
            if self.command == 'HEAD':
                return
            file.seek(start)
            remaining = end-start
            while remaining:
                block = file.read(min(remaining, 256 << 10))
                if not block:
                    break
                self.wfile.write(block)
                remaining -= len(block)

    def do_GET(self):
        try:
            self.route()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except Exception as exc:
            status = 404 if isinstance(exc, (KeyError, FileNotFoundError)) else 422
            if status != 404:
                traceback.print_exc()
            try:
                self.send(encode(dict(error=str(exc) or 'Could not read data')), 'application/json', status)
            except OSError:
                pass

    def route(self):
        port = self.server.server_port
        if self.headers.get('Host') not in (f'127.0.0.1:{port}', f'localhost:{port}'):
            return self.send(b'Forbidden', 'text/plain', 403)
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        path = url.path
        if path == '/api/status':
            return self.send(encode(dict(app='hades', settings=True)), 'application/json')
        if path.startswith(('/api/', '/portraits/')) and self.server.library is None:
            return self.send(encode(dict(error='Connect Global in Settings.')), 'application/json', 409)
        if m := re.fullmatch(r'/api/audio/([a-f0-9]{32})/(\d{1,6})', path):
            return self.media_file(media_cache.sound(self.server.library.inv, m[1], int(m[2])), 'audio/wav')
        if m := re.fullmatch(r'/api/movie/([a-f0-9]{32})', path):
            return self.media_file(media_cache.movie(self.server.library.inv, m[1]), 'video/mp4')
        if m := re.fullmatch(r'/api/bank-export/([a-f0-9]{32})', path):
            with converter.game_bank(self.server.library.inv, m[1], 'wav') as output:
                return self.attachment(output, 'Hades-audio.zip')
        if path == '/api/catalog':
            return self.send(self.server.catalog, 'application/json')
        if path == '/api/events':
            with self.server.lock:
                if self.server.events is None:
                    self.server.events = encode(events.build(self.server.library.inv))
                body = self.server.events
            return self.send(body, 'application/json')
        if path == '/api/archive':
            with self.server.lock:
                if self.server.media is None:
                    self.server.media = encode(archive.build(self.server.library.inv))
                body = self.server.media
            return self.send(body, 'application/json')
        if path.startswith('/api/download/'):
            with self.server.lock:
                name,body = archive.resolve_download(self.server.library,path[len('/api/download/'):])
            with (BytesIO(body) if isinstance(body,bytes) else body.open('rb')) as stream:
                return self.attachment(stream,name)
        if path == '/api/profiles':
            return self.send(self.server.profiles, 'application/json')
        if path == '/api/files':
            return self.send(self.server.files, 'application/json')
        if path == '/api/previews':
            return self.send(encode([p.stem for p in (CACHE/'portraits').glob('*.webp')
                                     if p.stem in self.server.library.inv.entries]), 'application/json')
        if match := re.fullmatch(r'/api/picture/([a-f0-9]{32})', path):
            lib = self.server.library
            if match[1] in lib.inv.art_sizes:
                # Remote artwork has its own Unity reader. Do not block browsing.
                return self.send(archive.picture(lib, match[1], 'preview' in query), 'image/png', ttl=3600)
        if m := re.fullmatch('/portraits/([a-f0-9]{32}).webp', path):
            if m[1] not in self.server.library.inv.entries:
                raise KeyError('Unknown portrait')
            return self.send((CACHE/'portraits'/f'{m[1]}.webp').read_bytes(), 'image/webp', ttl=86400)
        if path.startswith('/api/'):
            with self.server.lock:
                content, kind = self.asset(path, query)
            return self.send(content, kind, ttl=3600 if kind.startswith('image/') else 0)
        if path == '/':
            path = '/index.html'
        if re.fullmatch(r'/[\w-]+\.(js|css|html|woff2|svg)', path):
            file = ROOT / 'public' / path[1:]
            if file.is_file():
                return self.send(file.read_bytes(), mimetypes.guess_type(file)[0] or 'application/octet-stream')
        self.send(b'Not found', 'text/plain', 404)

    def asset(self, path, query):
        lib = self.server.library
        if m := re.fullmatch(r'/api/bank/([a-f0-9]{32})', path):
            return encode(audio_media.info(lib.inv, m[1])), 'application/json'
        if m := re.fullmatch('/api/sticker/([a-f0-9]{32})', path):
            return stickers.webp(lib, m[1]), 'image/webp'
        if m := re.fullmatch('/api/script/([0-9]{1,14})',path):
            from story_index import story_lines
            lines = story_lines(lib.inv, m[1])
            if not lines:
                raise KeyError('Script unavailable in this cache')
            return encode(lines), 'application/json'
        if path == '/api/script-search':
            return encode(archive.search_scripts(lib.inv,query.get('q',[''])[0])), 'application/json'
        if m := re.fullmatch('/api/picture/([a-f0-9]{32})',path):
            return archive.picture(lib,m[1],'preview' in query), 'image/png'
        if m := re.fullmatch('/api/hero/(1[0-9]{3})', path):
            import related
            return encode(dict(icons=related.icons(lib, m[1]), related=related.related(lib.inv, m[1]))), 'application/json'
        if m := re.fullmatch(r'/api/icon/([0-9a-f]{32}/-?\d+)', path):
            import related
            return related.icon_png(lib, m[1]), 'image/png'
        if m := re.fullmatch(r'/api/model/([0-9a-f]{32})(?:/(-?\d+))?', path):
            blob = lib.raw(m[1], m[2]) if m[2] else lib.model(m[1], 'preview' in query)
            return blob, 'application/octet-stream'
        if m := re.fullmatch(r'/api/clip/([0-9a-f]{32})/([0-9a-f]{32}/-?\d+)', path):
            return encode(lib.animation(m[1], m[2], query.get('lock') != ['0'])), 'application/json'
        if m := re.fullmatch(r'/api/contents/([0-9a-f]{32})', path):
            return encode(lib.contents(m[1])), 'application/json'
        if m := re.fullmatch(r'/api/timeline/([0-9a-f]{32})', path):
            return encode(archive.timeline(lib, m[1])), 'application/json'
        if m := re.fullmatch(r'/api/texture/([0-9a-f]{32}/-?\d+)', path):
            return lib.texture(m[1], 256 if 'preview' in query else 2048), 'image/png'
        raise KeyError("Entry not found")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--pick-folder', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--cache')
    parser.add_argument('--port', type=int, default=48931)
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('--offline', action='store_true', help='Use installed artwork only')
    parser.add_argument('--open', action=argparse.BooleanOptionalAction, default=getattr(sys, 'frozen', False))
    args = parser.parse_args()
    if args.pick_folder:
        return local_settings.picker()
    if args.open:
        address = f'http://127.0.0.1:{args.port}/'
        try:
            with urlopen(address+'api/status', timeout=1) as response:
                running = json.load(response).get('app') == 'hades'
        except (OSError,ValueError,AttributeError):
            running = False
        if running:
            webbrowser.open(address+'#catalog/hero')
            return
    server = LocalServer(('127.0.0.1', args.port), Handler)
    server.offline = args.offline
    server.encoders = Encoders()
    server.lock = threading.Lock()
    server.picker = threading.Lock()
    folder = args.cache or os.getenv('HADES_GLOBAL') or os.getenv('AG_CACHE') or local_settings.saved()
    server.first = folder is None
    if folder:
        server.folder = os.path.abspath(folder)
        print('Indexing Global', server.folder, flush=True)
        try:
            server.install(local_settings.open_global(server.folder, args.refresh))
        except Exception as exc:
            server.problem = str(exc)
            print('Choose a folder in Settings:', exc, flush=True)
    url = f'http://127.0.0.1:{server.server_port}/'
    print('Hades', server.library.inv.version if server.library else 'Setup', url, flush=True)
    if args.open:
        webbrowser.open(url+'#catalog/hero')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
