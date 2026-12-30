"""Exercise an isolated first run, Settings and both attachments in Chromium.

Create a disposable installation with .venv Python and --fixture FIRST.
Then use a Python with Playwright, --url pointing at a fresh copy of the
reader and the same --folder. Do not select an installation with user data.
"""
import argparse
from pathlib import Path
import urllib.request


def make(folder):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tests.test_delivery import fixture
    from tests.test_audio_media import _wav
    fixture(folder)
    (folder / 'sample.wav').write_bytes(_wav(812))


def check(url, folder):
    from portraits import browser, sync_playwright
    url = url.rstrip('/')
    wav = (folder / 'sample.wav').read_bytes()
    originals = {f: f.read_bytes() for f in folder.glob('*.ys')}
    assert len(originals) == 2
    with sync_playwright() as pw:
        app = browser(pw)
        p = app.new_page()
        errors = []
        p.on('pageerror', lambda e: errors.append(str(e)))
        p.goto(url)
        p.locator('#skipSetup').click()
        p.locator('#emptySettings').click()
        p.locator('#gameFolder').fill(str(folder.resolve()))
        with p.expect_navigation():
            p.locator('#connectFolder').click()
        p.wait_for_selector('#settings')
        print('Setup, skip and connect OK', flush=True)

        def attach(kind, file):
            with p.expect_file_chooser() as picker:
                p.get_by_role('button', name='Attach ' + kind).click()
            with p.expect_response(lambda r: '/api/import/' in r.url) as received:
                picker.value.set_files(file)
            assert received.value.ok, received.value.text()

        p.goto(url + '/#archive/audio?open=' + 'a'*32)
        p.wait_for_selector('#audioTrack')
        attach('audio', str(folder/'sample.wav'))
        with urllib.request.urlopen(url+'/api/audio/'+'a'*32+'/0') as response:
            assert response.read() == wav
        p.locator('#audioPanel audio').evaluate('el=>el.play()')
        print('WAV imported and playing', flush=True)
        p.locator('#close').click()
        p.goto(url + '/#archive/video?open=' + 'b'*32)
        p.wait_for_selector('#moviePanel')
        attach('video', dict(name='sample.usm', mimeType='application/octet-stream',
                             buffer=originals[folder/('b'*32+'.ys')]))
        p.wait_for_selector('#moviePanel video')
        with p.expect_download() as save:
            p.locator('#assetDetails a[data-download^="movie/"]').click()
        payload = save.value.path().read_bytes()
        assert payload[4:8] == b'ftyp' and len(payload) > 500
        print('Video imported, converted and downloaded', len(payload), flush=True)
        assert not errors, errors
        assert all(f.read_bytes()==old for f, old in originals.items())
        app.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--url')
    parser.add_argument('--folder', type=Path, required=True)
    parser.add_argument('--fixture', action='store_true')
    args = parser.parse_args()
    if args.fixture:
        make(args.folder)
    elif args.url:
        check(args.url, args.folder)
    else:
        parser.error('Choose --fixture or --url.')
