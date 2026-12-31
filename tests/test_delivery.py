"""Exercise the private reader and public pull origin over real loopback HTTP."""
from contextlib import contextmanager, redirect_stdout
from http.client import HTTPConnection
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import av
from PIL import Image

import cdn_export
import cdn_origin
import local_settings
import server
from tests.test_audio_media import _acb, _awb, _wav
from tests.test_movie_media import _test_cutscene


def fixture(folder: Path) -> tuple[str, str]:
    """Create an independent two-file Global installation in an empty directory."""
    folder.mkdir(parents=True, exist_ok=True)
    audio_key, movie_key = 'a' * 32, 'b' * 32
    entries = []
    for logical, key, payload in (
        ('se_story_0001.acb', audio_key, _acb(_awb([_wav(145), _wav(270)]))),
        ('SofdecAsset/story/story_0001.usm', movie_key, _test_cutscene()),
    ):
        with (folder / f'{key}.ys').open('xb') as file:
            file.write(payload)
        entries.append(f'{logical}|{key}|{len(payload)}')
    manifest = dict(appVersion=1, buildCode=7, versionName='v1.7', assetHashList=entries)
    with (folder / 'assethash_en_1_7_test.bytes').open('x', encoding='utf-8') as file:
        json.dump(manifest, file)
    return audio_key, movie_key


@contextmanager
def serving(httpd):
    with httpd:
        thread = threading.Thread(target=httpd.serve_forever, kwargs={'poll_interval': .02}, daemon=True)
        thread.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join()


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        for module in ('inventory', 'archive', 'server', 'cdn_origin', 'cdn_export',
                       'local_settings', 'cutscene_export', 'audio_media', 'media_cache'):
            self.enterContext(patch(module + '.CACHE', self.root / '.cache'))
        for module in ('cutscene_export', 'audio_media'):
            self.enterContext(patch(module + '.ROOT', self.root))
        self.game = self.root / 'Global test'
        self.audio, self.movie = fixture(self.game)
        self.originals = {p.name: p.read_bytes() for p in self.game.iterdir()}

    def request(self, httpd, path, *, method='GET', body=None, headers=None, status=200, mime=None):
        request_headers = dict(headers or {})
        if isinstance(httpd, cdn_origin.Server):
            request_headers['Origin'] = httpd.cors
        elif method == 'POST':
            request_headers.update({'Origin': f'http://127.0.0.1:{httpd.server_port}', 'X-AG-Local': '1'})
        conn = HTTPConnection('127.0.0.1', httpd.server_port, timeout=15)
        try:
            conn.request(method, path, body=body, headers=request_headers)
            response = conn.getresponse()
            data = response.read()
            self.assertEqual(response.status, status, (method, path, data[:256]))
            if mime:
                self.assertEqual(response.headers.get_content_type(), mime)
            if isinstance(httpd, cdn_origin.Server):
                self.assertEqual(response.headers['Access-Control-Allow-Origin'], httpd.cors)
            if method == 'HEAD':
                self.assertEqual(data, b'')
            elif response.headers.get('Content-Length'):
                self.assertEqual(int(response.headers['Content-Length']), len(data))
            return response.headers, data
        finally:
            conn.close()

    def data(self, httpd, path, **kwargs):
        return json.loads(self.request(httpd, path, mime='application/json', **kwargs)[1])

    def check_range(self, httpd, path, expected, mime):
        headers, _ = self.request(httpd, path, method='HEAD', mime=mime)
        self.assertEqual(int(headers['Content-Length']), len(expected))
        self.assertEqual(headers['Accept-Ranges'], 'bytes')
        for spec, start, end in [('4-19', 4, 20), ('-8', len(expected) - 8, len(expected))]:
            headers, data = self.request(httpd, path, headers={'Range': 'bytes=' + spec},
                                         status=206, mime=mime)
            self.assertEqual(data, expected[start:end])
            self.assertEqual(headers['Content-Range'], f'bytes {start}-{end-1}/{len(expected)}')
            if isinstance(httpd, cdn_origin.Server):
                self.assertIn('Content-Range', headers['Access-Control-Expose-Headers'])
        headers, _ = self.request(httpd, path, headers={'Range': f'bytes={len(expected)}-'}, status=416)
        self.assertEqual(headers['Content-Range'], f'bytes */{len(expected)}')

    def test_local_portrait_cache_accepts_only_active_models(self):
        local = server.LocalServer(('127.0.0.1', 0), server.Handler)
        local.lock = threading.Lock()
        key = 'c' * 32
        local.library = SimpleNamespace(inv=SimpleNamespace(entries={key: {}, self.audio: {}}))
        local.portrait_keys = {key}
        image = BytesIO()
        Image.new('RGBA', (384, 384), 'red').save(image, 'WEBP')
        with serving(local):
            path = '/api/portraits/' + key
            self.data(local, '/api/portraits/' + self.audio, method='POST', body=image.getvalue(), status=422)
            self.data(local, path, method='POST', body=b'invalid', status=422)
            self.assertEqual(self.data(local, '/api/previews'), [])
            self.data(local, path, method='POST', body=image.getvalue())
            self.assertEqual(self.data(local, '/api/previews'), [key])
            url = '/portraits/' + key + '.webp'
            cached = self.request(local, url, mime='image/webp')[1]
            self.assertEqual(Image.open(BytesIO(cached)).size, (384, 384))
            self.data(local, path, method='POST', body=b'invalid', status=422)
            self.assertEqual(self.request(local, url)[1], cached)

    def test_file_conversion_without_installation(self):
        local = server.LocalServer(('127.0.0.1', 0), server.Handler)
        bank = _awb([_wav(145), _wav(270)])
        acb = _acb(bank, True)
        with serving(local):
            for target, mime in [('flac', 'audio/flac'), ('mp3', 'audio/mpeg')]:
                _, data = self.request(local, '/api/convert/file/' + target, method='POST',
                                       body=_wav(), mime=mime)
                with av.open(BytesIO(data)) as encoded:
                    samples = sum(f.samples for f in encoded.decode(audio=0))
                    # Low-rate MP3 has a decoder delay of up to one frame.
                    self.assertAlmostEqual(samples, 3000, delta=576 if target == 'mp3' else 0)
            _, data = self.request(local, '/api/convert/file/mp4', method='POST',
                                   body=_test_cutscene(), mime='video/mp4')
            with av.open(BytesIO(data)) as video:
                self.assertEqual([s.cctx.name for s in video.streams], ['h264', 'aac'])
                self.assertEqual(len(list(video.decode(video=0))), 24)
            _, data = self.request(local, '/api/convert/file/wav', method='POST',
                                   body=_test_cutscene(), mime='audio/wav')
            with av.open(BytesIO(data)) as audio:
                self.assertEqual(sum(f.samples for f in audio.decode(audio=0)), 48000)
            _, data = self.request(local, '/api/convert/bank/wav', method='POST',
                                   headers={'X-AG-AWB-Size': str(len(bank))}, body=acb + bank,
                                   mime='application/zip')
            with ZipFile(BytesIO(data)) as result:
                index = json.loads(result.read('manifest.json'))
                self.assertEqual([t['waveId'] for t in index], [5, 7])
                self.assertEqual(result.read(index[0]['file']), _wav(145))
            self.request(local, '/api/convert/bank/wav', method='POST', body=acb, status=422)
            self.request(local, '/api/convert/file/mp4', method='POST',
                         body=_test_cutscene()[:-50], status=422)
            self.request(local, '/api/convert/file/mp4', method='GET', status=409)
            self.assertIsNone(local.library)

    def test_setup_import_and_cdn(self):
        local = server.LocalServer(('127.0.0.1', 0), server.Handler)
        local.lock = threading.Lock()
        local.picker = threading.Lock()

        def settings(action, **options):
            return self.data(local, '/api/settings', method='POST',
                             body=json.dumps(dict(action=action, **options)).encode())

        wav = _wav(812)
        with serving(local):
            self.assertIsNone(local_settings.saved())
            self.assertTrue(self.data(local, '/api/status')['settings'])
            self.assertTrue(settings('read')['first'])
            skipped = settings('disconnect')
            self.assertFalse(skipped['first'])
            self.assertFalse(skipped['connected'])
            self.assertEqual(local_settings.saved(), '')
            self.assertIn('error', self.data(local, '/api/catalog', status=409))
            self.assertTrue(settings('connect', folder=str(self.game))['connected'])
            self.assertEqual(local_settings.saved(), str(self.game))
            self.assertEqual(self.data(local, '/api/catalog')['region'], 'global')
            self.assertEqual(self.data(local, '/api/events'), [])
            bank = self.data(local, '/api/bank/' + self.audio)
            self.assertEqual(bank['tracks'][0]['name'], 'voice_0001')
            audio_path = f'/api/audio/{self.audio}/0'
            self.assertEqual(self.request(local, audio_path, mime='audio/wav')[1], _wav(145))
            result = self.data(local, f'/api/import/{self.audio}/0/wav', method='POST', body=wav)
            self.assertEqual(result['sourceKind'], 'WAV')
            self.assertEqual(self.request(local, audio_path)[1], wav)
            self.assertEqual(self.request(local, f'/api/audio/{self.audio}/1')[1], _wav(270))
            _, data = self.request(local, f'/api/convert/bank/{self.audio}/wav', method='POST',
                                   body=b'', mime='application/zip')
            with ZipFile(BytesIO(data)) as result:
                index = json.loads(result.read('manifest.json'))
                self.assertEqual(result.read(index[0]['file']), wav)
                self.assertEqual(result.read(index[1]['file']), _wav(270))
            self.check_range(local, audio_path, wav, 'audio/wav')
            movie_path = '/api/movie/' + self.movie
            _, automatic = self.request(local, movie_path, mime='video/mp4')
            self.check_range(local, movie_path, automatic, 'video/mp4')
            _, bundle = self.request(local, '/api/zip', method='POST', body=json.dumps([
                dict(id='movie/' + self.movie, label='scene'),
                dict(id='bank/' + self.audio, label='voices'),
            ]).encode(), mime='application/zip')
            with ZipFile(BytesIO(bundle)) as result:
                report = json.loads(result.read('media-report.json'))
                self.assertEqual(len(report), 3)
                self.assertTrue(all('file' in item for item in report))
                self.assertEqual(result.read(report[1]['file']), wav)
            _, converted = self.request(local, movie_path, method='POST', body=b'', mime='video/mp4')
            result = self.data(local, f'/api/import/{self.movie}/movie/mp4', method='POST', body=converted)
            self.assertEqual(result['sourceKind'], 'MP4')
            _, preview = self.request(local, movie_path, method='POST', body=b'', mime='video/mp4')
            self.assertEqual(len(preview), result['size'])
            with av.open(BytesIO(preview)) as clip:
                self.assertEqual(sum(1 for _ in clip.decode(video=0)), 24)
            self.assertEqual(self.data(local, '/api/bank/' + self.movie)['tracks'][0]['codec'], 'AAC')
            self.assertFalse(settings('disconnect')['connected'])

        # Reopen the installation independently. Imported media must survive a restart.
        inv = local_settings.open_global(str(self.game))
        output = self.root / 'public-cdn'
        args = SimpleNamespace(output=output, key=[], limit=None, section='all',
                               originals='copy', force=False, reserve_mb=1)
        export = cdn_export.Export(inv, args)
        with redirect_stdout(StringIO()):
            export.run()
        self.assertEqual(export.errors, {})
        self.assertEqual(json.loads((output / 'api/events.json').read_bytes()), [])
        static_bank = json.loads((output / f'api/bank/{self.audio}.json').read_bytes())
        self.assertTrue(all(track['published'] for track in static_bank['tracks']))
        self.assertEqual((output / f'api/audio/{self.audio}/0.wav').read_bytes(), wav)
        self.assertEqual({p.name: p.read_bytes() for p in self.game.iterdir()}, self.originals)

        remote = cdn_origin.Server(('127.0.0.1', 0), cdn_origin.Handler)
        remote.cors = 'https://reader.example'
        remote.origin = cdn_origin.Origin(inv, output)
        with serving(remote):
            self.assertTrue(remote.origin.prepared)
            self.assertEqual(self.data(remote, '/api/events.json'), [])
            self.assertEqual(self.data(remote, '/api/movies.json'), [self.movie])
            bank = self.data(remote, f'/api/bank/{self.audio}.json')
            self.assertEqual(bank['tracks'][0]['sourceKind'], 'WAV')
            self.assertEqual(bank['tracks'][0]['name'], 'voice_0001')
            for key in (self.audio, self.movie):
                _, original = self.request(remote, f'/api/original/{key}.ys', mime='application/octet-stream')
                self.assertEqual(original, self.originals[key + '.ys'])
            mp4_path = f'/api/movie/{self.movie}.mp4'
            _, mp4 = self.request(remote, mp4_path, mime='video/mp4')
            with av.open(BytesIO(mp4)) as clip:
                self.assertEqual(sum(1 for _ in clip.decode(video=0)), 24)
            for path, body, mime in ((f'/api/audio/{self.audio}/0.wav', wav, 'audio/wav'),
                                     (mp4_path, mp4, 'video/mp4')):
                headers, _ = self.request(remote, path, method='OPTIONS', status=204,
                                          headers={'Access-Control-Request-Headers': 'Range'})
                self.assertIn('Range', headers['Access-Control-Allow-Headers'])
                self.assertNotIn('POST', headers['Access-Control-Allow-Methods'])
                self.check_range(remote, path, body, mime)
            self.request(remote, f'/api/audio/{self.audio}/99.wav', status=404)
            self.request(remote, '/api/settings', status=404)
