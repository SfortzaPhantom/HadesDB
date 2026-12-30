"""Exercise chapter joins, animated exports and the static CDN routes in Chromium."""
import io
import json
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright

from portraits import URL, browser


def check(page):
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('response', lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None)
    page.set_default_timeout(45000)

    def download(selector):
        with page.expect_download() as job:
            page.locator(selector).first.click()
        result = job.value
        assert not result.failure()
        payload = Path(result.path()).read_bytes()
        print(result.suggested_filename, len(payload), flush=True)
        result.delete()
        return payload

    page.goto(URL)
    page.wait_for_selector('#cards article')
    assert page.title() == 'Characters · Hades'
    assert page.locator('#cards article').count() == 88
    page.select_option('#groupBy', 'character')
    assert page.locator('#cards .groupHeading').filter(has_text='Verthandi').count() == 1
    page.fill('#dbQuery', '哈迪斯')
    assert page.locator('#cards article').count() == 1
    page.click('a[href="#catalog/chibi"]')
    page.wait_for_selector('a.on[href="#catalog/chibi"]')
    assert page.locator('#groupBy').input_value() == 'owner'
    page.click('#storyNav')
    page.wait_for_selector('.book')
    print(page.locator('#bookResults .groupHeading').all_inner_texts(), flush=True)
    assert page.locator('.book[href$="Chapter+27"]').count() == 0
    page.click('.book[href$="Chapter+9"]')
    page.wait_for_selector('#bookJump')
    assert '岁在龙蛇' in page.title()
    rows = page.locator('.sceneRow')
    assert '101091001' in rows.nth(9).inner_text()
    assert 'Cutscenes' in rows.nth(10).inner_text()
    rows.nth(9).click()
    page.wait_for_selector('#saveText:enabled')
    assert page.locator('.speech').count() == 87
    assert page.locator('.linkedArt a').count()
    page.click('.next')
    assert 'story_1010910' in page.inner_text('.videoCover')
    assert download('#assetDetails a[href^="/api/download/original/"]').startswith(b'CRID')
    page.click('#close')
    for section in ['scripts', 'video', 'timeline', 'stories', 'bg', 'cg', 'stage']:
        page.select_option('#bookFilter', section)
        assert page.locator('.sceneRow').count() > 0
    page.set_viewport_size({'width': 390, 'height': 850})
    assert page.evaluate('document.querySelector("#shelf").scrollWidth <= innerWidth')
    page.select_option('#sectionPicker', 'sticker')
    page.wait_for_selector('.entry.sticker')
    page.select_option('[data-facet="series"]', 'Animated')
    assert page.inner_text('#matches') == '38'
    page.locator('.openEntry').first.click()
    page.wait_for_selector('#stillSticker')
    with Image.open(io.BytesIO(download('#assetDetails a.accent'))) as image:
        assert image.is_animated and image.n_frames > 1
    page.click('#stillSticker')
    assert '/picture/' in page.get_attribute('#originalArt', 'src')
    page.click('#stillSticker')
    assert '/sticker/' in page.get_attribute('#originalArt', 'src')
    page.click('#close')
    page.locator('[data-pick]').first.check()
    with ZipFile(io.BytesIO(download('#zipMedia'))) as z:
        assert z.namelist()[0].endswith('.webp')
        assert Image.open(io.BytesIO(z.read(z.namelist()[0]))).is_animated
    page.click('#clearMedia')
    page.set_viewport_size({'width': 1280, 'height': 830})
    page.goto(URL+'#archive/scripts?q=长剑')
    page.wait_for_selector('#searchStatus:text("scripts with matching lines")')
    page.locator('.openEntry').first.click()
    page.wait_for_selector('.speech.hit')
    page.click('#close')
    page.goto(URL+'#profile/hero/1042')
    page.wait_for_selector('#toStudio')
    assert page.locator('#clip option').count() == 101
    page.click('#renderExport')
    page.click('[data-format=bvh]')
    data = download('#saveJob')
    assert data.startswith(b'HIERARCHY') and b'MOTION' in data
    page.click('[data-format=json]')
    motion = json.loads(download('#saveJob'))
    assert motion['rig']['nodes'] and motion['tracks']
    page.click('#cancelJob')
    assert not errors, errors[:5]
    print('Hades archive, stickers, grouping, chapter joins, Hades BVH and JSON passed', flush=True)


if __name__ == '__main__':
    with sync_playwright() as runtime:
        app = browser(runtime)
        check(app.new_page(viewport={'width': 1440, 'height': 900}, accept_downloads=True))
        app.close()
