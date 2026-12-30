"""Run against the loopback server and the user's PC 307/334 data."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright
from portraits import URL, ROOT, browser


def validate(file):
    data = file.read_bytes()
    assert data[:4] == b'glTF' and struct.unpack_from('<I', data, 8)[0] == len(data)
    obj = json.loads(data[20:20+struct.unpack_from('<I', data, 12)[0]])
    assert len(obj['meshes']) == 6 and len(obj['skins']) == 5
    assert any(v['target']['path'] == 'weights' for v in obj['animations'][0]['channels'])
    subprocess.run(['node', '--input-type=module', '-e', """
        import validator from 'gltf-validator'
        import fs from 'node:fs'
        const report=await validator.validateBytes(new Uint8Array(fs.readFileSync(process.argv[1])))
        const {numErrors,numWarnings,messages}=report.issues
        console.log('GLB',numErrors,'errors',numWarnings,'warnings')
        if(numErrors||numWarnings){ console.error(messages.slice(0,5)); process.exitCode=1 }
        """, str(file)], cwd=ROOT, check=True)


def check(p):
    instance = browser(p)
    page = instance.new_page(viewport={'width': 1440, 'height': 920})
    page.set_default_timeout(25000)
    failures = []
    page.on('pageerror', lambda e: failures.append(str(e)))
    page.on('requestfailed', lambda r: failures.append(f'{r.failure} {r.url}') if 'ABORTED' not in str(r.failure) else None)
    page.on('response', lambda r: failures.append(f'{r.status} {r.url}') if r.status>=400 else None)
    page.on('console', lambda m: failures.append(m.text[:180]) if m.type == 'error' else None)
    def loaded():
        page.wait_for_selector('#loader',state='hidden')
        page.wait_for_selector('#title h1')
        page.wait_for_timeout(200)
        assert not page.locator('#notice').is_visible(), page.locator('#notice').text_content()
    page.goto(URL+'#catalog/hero')
    page.wait_for_selector('#cards article')
    assert page.locator('#cards article').count()==88
    page.fill('#dbQuery','Rapid Stab')
    assert page.locator('#cards article').count()>=1
    page.click('#cards [data-star="hero/1084"]')
    page.click('#dbStars')
    assert page.locator('#cards article').count()==1
    page.click('#cards [data-group]')
    page.wait_for_selector('#toStudio')
    loaded()
    assert page.locator('#title h1').inner_text()=='Verthandi'
    page.click('#filterLibrary')
    page.fill('#query','1084')
    assert page.locator('#list .item').count()==1
    page.fill('#query','')
    page.keyboard.press('Escape')
    assert not page.locator('#query').is_visible()
    assert page.locator('.bioGrid').inner_text().find('Runic Blade')>=0
    assert page.locator('#d-content .chips button').count()==3
    page.click('.d-tabs button:nth-child(2)')
    page.wait_for_selector('.skill [data-anim]')
    page.click('#play')
    page.wait_for_selector('#play[data-icon="Play"]')
    page.locator('.skill [data-icon]').first.click()
    page.wait_for_selector('.imageView img')
    page.click('#close')
    page.click('.skill [title*="skill_qte"]')
    page.wait_for_selector('#end:text("4.33")')
    page.locator('.actionData').nth(4).locator('summary').click()
    page.locator('.actionData').nth(4).locator('[data-time="2"]').first.click()
    assert page.locator('#now').inner_text()=='2.00'
    print('Character, metadata, favorites, action timeline OK')
    with page.expect_download() as downloaded:
        page.click('#export')
    with tempfile.TemporaryDirectory(dir=ROOT/'.cache') as folder:
        path=Path(folder)/'verthandi.glb'
        downloaded.value.save_as(path)
        validate(path)
    page.click('.d-tabs button:nth-child(3)')
    page.locator('[data-tex]').first.click()
    page.wait_for_selector('.imageView img')
    page.locator('.imageView img').evaluate('img=>img.decode()')
    page.click('#close')
    page.click('.d-tabs button:nth-child(4)')
    assert page.locator('#d-content .jump').count()>0
    page.click('.d-tabs button:first-child')
    with page.expect_response('**/api/model/*'):
        page.locator('#d-content .chips button').last.click()
    page.wait_for_selector('#toStudio')
    page.click('#toStudio')
    page.wait_for_selector('#variant')
    loaded()
    assert page.locator('#outfit').input_value()=='04'
    assert page.locator('[data-part]').count()>=4
    page.locator('[data-part]').first.click()
    assert page.locator('[data-part]').first.get_attribute('aria-pressed')=='false'
    page.click('#all')
    page.click('[data-tab="morphs"]')
    page.locator('[data-shape]').first.fill('50')
    page.wait_for_selector('#play[data-icon="Play"]')
    page.click('[data-tab="env"]')
    page.click('[data-bg="2"]')
    page.check('#transparent')
    page.click('#bones')
    page.click('#wire')
    with page.expect_download() as downloaded:
        page.click('#photo')
    assert Path(downloaded.value.path()).read_bytes()[:8]==b'\x89PNG\r\n\x1a\n'
    page.click('#restore')
    page.click('[data-tab="parts"]')
    print('Image viewer, links, skin swap, morphs, visibility, camera, PNG OK')
    page.click('#browse')
    page.fill('#fileQuery','comchar/artresources/char/hero/1084.ys')
    page.wait_for_selector('[data-key="6614ea0c31d7ff6df7800604d647af02"]')
    page.click('[data-key="6614ea0c31d7ff6df7800604d647af02"]')
    page.wait_for_selector('[data-idx]')
    page.locator('button[data-idx]').filter(has_text='Mesh').first.click()
    page.wait_for_selector('#rawMesh')
    loaded()
    assert page.locator('#rawMesh option').count()==29
    for route in ['view/monster/2017','view/weapon/1012','view/chibi/1084','view/npc/10083','view/hero/1045']:
        with page.expect_response('**/api/model/*'):
            page.goto(URL+'#'+route)
        page.wait_for_selector('#variant')
        loaded()
        print(route,page.locator('#stats').inner_text().replace('\n',' / '))
    page.set_viewport_size({'width':390,'height':844})
    page.click('#showLibrary')
    page.fill('#query','1084')
    page.locator('#list .item button[data-group]').first.click()
    page.wait_for_selector('#title h1:text("Verthandi")')
    loaded()
    page.click('#showSettings')
    page.click('#inspector .closePanel')
    page.click('#menu')
    page.click('nav [data-nav="hero"]')
    page.wait_for_selector('#dbQuery')
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    with page.expect_response('**/api/refresh') as response:
        page.click('#refresh')
    assert response.value.status==200
    page.wait_for_selector('#cards article')
    assert not failures, failures
    print('Mobile layout and refresh OK. No uncaught exceptions, HTTP or console errors')
    instance.close()


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    with sync_playwright() as runtime:
        check(runtime)
