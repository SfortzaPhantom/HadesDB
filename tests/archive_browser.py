"""Round-trip checks against the local archive, with an isolated Chromium profile."""
import io
import struct
from pathlib import Path
from zipfile import ZipFile
from playwright.sync_api import sync_playwright
from portraits import URL, browser


def png(data):
    assert data.startswith(b'\x89PNG\r\n\x1a\n')
    return struct.unpack_from('>II',data,16)


def check(p):
    app=browser(p)
    page=app.new_page(viewport={'width':1440,'height':920}, accept_downloads=True)
    page.set_default_timeout(30000)
    failures=[]
    page.on('pageerror',lambda e: failures.append(str(e)))
    page.on('response',lambda r: failures.append(f'{r.status} {r.url}') if r.status>=400 else None)
    page.on('console',lambda msg: failures.append(msg.text) if msg.type=='error' else None)
    page.on('requestfailed',lambda r:failures.append(f'{r.failure} {r.url}') if 'ABORTED' not in str(r.failure) else None)
    def get(selector):
        with page.expect_download(timeout=60000) as action:
            page.locator(selector).first.click()
        d=action.value
        assert not d.failure()
        contents=Path(d.path()).read_bytes()
        print('download',d.suggested_filename,len(contents))
        d.delete()
        return contents
    def packed(selector, count=None):
        with ZipFile(io.BytesIO(get(selector))) as z:
            assert not z.testzip()
            assert len(z.namelist())==(count or len(z.namelist()))>0
            assert len(set(z.namelist()))==len(z.namelist())
            print('PNG files',len(z.namelist()),'first dimensions',png(z.read(z.namelist()[0])))
    def goto(s):
        page.goto(URL+'#archive/'+s)
        page.wait_for_selector('.entry.'+s.split('?')[0])
    goto('cg')
    assert page.get_attribute('html','lang')=='en'
    assert page.locator('#mediaGrid .entry').count()==30
    page.select_option('#sortMedia','name')
    page.fill('#mediaQuery','AS0101')
    page.locator('.openEntry').first.click()
    page.wait_for_selector('#originalArt')
    dims=page.locator('#originalArt').evaluate('async img=>{await img.decode();return [img.naturalWidth,img.naturalHeight]}')
    assert png(get('#assetDetails a.accent'))==tuple(dims)
    assert dims[0]>1000
    assert get('#assetDetails a[href^="/api/download/jpeg/"]').startswith(b'\xff\xd8')
    assert b'UnityFS' in get('#assetDetails a.soft')[:128]
    page.click('#close')
    page.fill('#mediaQuery','')
    page.locator('[data-pick]').nth(0).check()
    page.locator('[data-pick]').nth(1).check()
    packed('#zipMedia',2)
    page.click('#clearMedia')
    page.locator('[data-fav]').first.click()
    page.click('#mediaStars')
    assert page.locator('.entry').count()==1
    page.click('#mediaReset')
    page.wait_for_selector('.entry.cg')
    page.click('.shelfBar button[title="Next page"]')
    assert page.locator('.shelfBar input').input_value()=='2'
    page.locator('.openEntry').first.click()
    first=page.inner_text('#modalTitle')
    page.keyboard.press('ArrowRight')
    assert page.inner_text('#modalTitle')!=first
    page.keyboard.press('Escape')
    goto('bg')
    goto('scripts?q=101091001')
    page.locator('.openEntry').first.click()
    page.wait_for_selector('#saveText:enabled')
    assert page.locator('.speech').count()==87
    assert page.locator('.linkedArt a').count()>0
    assert '109101001' in get('#saveText').decode()
    page.locator('.linkedArt a').first.click()
    page.wait_for_selector('#originalArt')
    page.click('#close')
    goto('scripts')
    page.fill('#mediaQuery','长剑')
    page.wait_for_selector('#searchStatus:text("scripts with matching lines")')
    page.locator('.openEntry').first.click()
    page.wait_for_selector('.speech.hit')
    assert '长剑' in page.inner_text('.speech.hit')
    page.click('#close')
    goto('stories?q=1010910')
    page.locator('.openEntry').first.click()
    assert '1010910' in page.inner_text('#modalTitle')
    assert len(page.locator('.speech p').all())==17
    assert b'Orochi' in get('#saveText')
    page.select_option('#langView','both')
    assert len(page.locator('.speech p').all())>17
    page.locator('#assetDetails a[href^="#archive/video"]').first.click()
    page.wait_for_selector('.videoCover')
    assert '1010910' in page.inner_text('.videoCover')
    assert get('#assetDetails a[href^="/api/download/original/"]').startswith(b'CRID')
    page.click('#close')
    page.select_option('#sortMedia','duration')
    page.select_option('[data-facet="series"]','Main Story')
    assert 'Main Story' in page.locator('.entry').first.inner_text()
    goto('audio?hero=1084')
    assert get('a[href^="/api/download/original/"]').startswith(b'@UTF')
    goto('functors?hero=1084')
    assert page.locator('.entry').count()==1
    page.locator('.openEntry').first.click()
    page.wait_for_selector('#refImage')
    assert 'Vieruodis' in page.inner_text('#modalTitle')
    packed('#allArt',4)
    page.locator('#assetDetails a[href="#profile/hero/1084"]').click()
    page.wait_for_selector('#toStudio')
    page.wait_for_selector('a.jump[href^="#archive/functors"]')
    page.click('[data-section="2"]')
    packed('#mapsZip')
    packed('#iconsZip')
    page.click('[data-section="1"]')
    page.click('details.guide summary')
    assert 'Rapid Stab' in page.inner_text('details.guide')
    page.keyboard.press('Control+k')
    page.wait_for_selector('#mediaQuery')
    page.fill('#mediaQuery','Rapid Stab')
    page.wait_for_selector('.entry.hero')
    page.select_option('[data-facet="kind"]','text')
    assert 'Rapid Stab' in page.inner_text('#mediaGrid')
    goto('sigils')
    page.locator('.openEntry').first.click()
    page.wait_for_selector('.refCard')
    assert page.locator('.slot').count()==6
    page.click('#close')
    page.set_viewport_size({'width':390,'height':844})
    for k in ['cg','functors','video','stories','bg','sprite','expression','avatar','timeline','art','sticker','item']:
        page.select_option('#sectionPicker',k)
        page.wait_for_selector('.entry.'+k)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth && document.querySelector("#shelf").scrollWidth <= document.querySelector("#shelf").clientWidth+1'), k
    page.wait_for_timeout(300)
    assert not failures, failures[:5]
    print('Archive, links, metadata, full-text search, downloads and mobile OK')
    app.close()


if __name__=='__main__':
    with sync_playwright() as runtime:
        check(runtime)
