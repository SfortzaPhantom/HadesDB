"""Exercise inline playback and downloads against an isolated synthetic installation.

Run with Playwright, Chromium and the project Python dependencies available.
"""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from unittest.mock import patch
from contextlib import ExitStack
from zipfile import ZipFile

import av
from playwright.sync_api import sync_playwright

import server
from inventory import Inventory
from tests.portraits import browser
from tests.test_delivery import fixture


def main():
    with TemporaryDirectory() as temp, ExitStack() as stack:
        root = Path(temp).resolve()
        cache = root / 'cache'
        cache.mkdir()
        for module in ('inventory', 'archive', 'server', 'local_settings', 'cutscene_export',
                       'audio_media', 'media_cache'):
            stack.enter_context(patch(module + '.CACHE', cache))
        for module in ('cutscene_export', 'audio_media'):
            stack.enter_context(patch(module + '.ROOT', root))
        audio, movie = fixture(root / 'game')
        app = server.LocalServer(('127.0.0.1', 0), server.Handler)
        app.lock = Lock()
        app.picker = Lock()
        app.offline = True
        app.install(Inventory(root / 'game', region='global'))
        thread = Thread(target=app.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                chromium = browser(pw)
                page = chromium.new_page(accept_downloads=True, bypass_csp=True)
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                url = f'http://127.0.0.1:{app.server_port}/'
                page.goto(url + '#archive/video')
                page.wait_for_selector('.entry.video .inlineMedia video')
                page.wait_for_function('document.querySelector(".entry.video video").readyState >= 1')
                page.locator('.entry.video video').first.evaluate('el => { el.muted=true; el.play() }')
                page.wait_for_function('document.querySelector(".entry.video video").readyState >= 2')
                with page.expect_download() as save:
                    page.locator('.entry.video > a[data-download^="movie/"]').first.click()
                with av.open(save.value.path()) as clip:
                    assert len(list(clip.decode(video=0))) == 24
                page.goto(url + '#archive/audio')
                page.wait_for_selector('.entry.audio .inlineMedia audio')
                page.wait_for_function('document.querySelector(".entry.audio audio").readyState >= 1')
                page.locator('.entry.audio audio').first.evaluate('el => { el.muted=true; el.play() }')
                page.wait_for_function('document.querySelector(".entry.audio audio").readyState >= 2')
                with page.expect_download() as save:
                    page.locator('.entry.audio > a[data-download^="bank/"]').first.click()
                with ZipFile(BytesIO(save.value.path().read_bytes())) as bank:
                    assert 'manifest.json' in bank.namelist()
                    assert len([n for n in bank.namelist() if n.endswith('.wav')]) == 2
                page.locator('.entry.audio .openEntry').first.click()
                page.wait_for_selector('#audioPanel audio')
                page.locator('#close').click()
                page.locator('#themeToggle').click()
                assert page.get_attribute('html', 'data-theme') == 'dark'
                page.reload()
                assert page.get_attribute('html', 'data-theme') == 'dark'
                assert not errors, errors
                chromium.close()
        finally:
            app.shutdown()
            app.server_close()
            thread.join()


if __name__ == '__main__':
    main()
