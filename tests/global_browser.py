"""Headless Global acceptance checks against an active local or hosted reader."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright
from portraits import browser


def verify(url, shots=None):
    errors = []
    with sync_playwright() as pw:
        app = browser(pw)
        p = app.new_page(viewport={'width': 1366, 'height': 768})
        p.set_default_timeout(90000)
        p.on('pageerror', lambda e: errors.append(str(e)))
        p.on('response', lambda r: errors.append(f'{r.status} {r.url}') if r.status >= 400 else None)

        def visit(route, selector):
            p.goto(url.rstrip('/') + '/#' + route)
            p.wait_for_selector(selector)
            print(route, p.title(), flush=True)

        def shot(name):
            if shots:
                p.screenshot(path=str(shots / (name + '.png')))

        def image(selector):
            p.locator(selector).first.evaluate('x=>x.decode()')
            return p.locator(selector).evaluate('x=>[x.naturalWidth,x.naturalHeight]')

        visit('catalog/weapon', '#cards article')
        weapon=p.locator('#cards article').filter(has=p.locator('code',has_text='1084')).first
        weapon.locator('img[src]').wait_for()
        weapon.locator('img').evaluate('img=>img.decode()')
        shot('weapons')
        visit('archive/gallery', '.gTile')
        assert p.locator('.gTile').count() == 8
        p.locator('.gTile img').evaluate_all('xs=>Promise.all(xs.map(i=>i.decode()))')
        shot('gallery')
        p.locator('[data-section="world"]').click()
        p.wait_for_selector('.gArticle')
        assert int(p.locator('#matches').inner_text()) > 100
        visit('archive/events', '.eventTile')
        p.wait_for_timeout(800)
        shot('events')
        p.locator('.eventTile').filter(has_text='Kadas Holiday Race').first.click()
        p.wait_for_selector('.eventHero')
        image('.eventHero img')
        shot('kadas')
        p.locator('.eventLead [data-event-row]').click()
        p.wait_for_selector('#readerWords')
        p.locator('#readerSeek').evaluate("x=>{x.value=1;x.dispatchEvent(new Event('input'))}")
        assert p.locator('#readerName').inner_text() == 'Verthandi'
        assert p.locator('#readerWords').inner_text() == 'Made up your mind?'
        assert p.locator('#readerTrack').inner_text() == 'Where Heroes Gather'
        print('Art sizes', image('#readerActor'), image('#readerBg'), flush=True)
        p.wait_for_selector('#readerExpression:not([hidden])')
        shot('reader')
        p.keyboard.press('ArrowRight')
        assert p.locator('#readerName').inner_text() == 'Izanami'
        p.keyboard.press('r')
        p.wait_for_selector('#readingLog')
        p.keyboard.press('r')
        p.keyboard.press('u')
        p.wait_for_selector('.cleanScene')
        p.keyboard.press('u')
        p.locator('#close').click()
        visit('archive/chapters?book=Chapter+0&open=stories-1030002&line=103000201', '#readerWords')
        assert p.locator('#readerName').inner_text() == 'Verthandi'
        assert p.locator('#readerWords').inner_text() == 'Admin?'
        assert p.locator('#readerCount').inner_text() == '1 / 88'
        image('#readerBg')
        shot('chapter0')
        p.keyboard.press('ArrowRight')
        assert "terminal" in p.locator('#readerWords').inner_text()
        p.locator('#close').click()
        visit('archive/gallery?section=illustrations&open=1000101', '.gArtModal img')
        assert image('.gArtModal img')[0] > 1200
        print(p.locator('.gArtModal [role=status]').inner_text(), flush=True)
        shot('illustration')
        p.locator('#close').click()
        visit('archive/chapters?book=Chapter+9&open=scripts-101091001&line=109101004', '#readerWords')
        assert p.locator('#readerName').inner_text() == 'Tsukuyomi'
        p.locator('#readingScene .next').click()
        p.wait_for_selector('#moviePanel')
        assert 'story_1010910.usm' in p.locator('#assetDetails .path').inner_text()
        shot('movie')
        p.locator('#close').click()
        visit('view/extra/6071', '#title h1')
        p.locator('#title h1').filter(has_text='Hel').wait_for()
        shot('hel')
        visit('view/chibi/6001', '#title h1')
        p.locator('#title .overline').filter(has_text='6001').wait_for()
        p.wait_for_timeout(700)
        shot('chibi')
        p.set_viewport_size({'width': 390, 'height': 844})
        visit('archive/events?id=4343601', '.eventLibrary')
        shot('mobile')
        assert p.evaluate("document.querySelector('header').scrollWidth<=innerWidth+1")
        print('Errors', errors[:6], flush=True)
        assert not errors
        app.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', default='http://127.0.0.1:48931')
    parser.add_argument('--shots', type=Path)
    args = parser.parse_args()
    verify(args.url, args.shots)
