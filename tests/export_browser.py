"""Verify downloaded renders with independent decoders and the Khronos validator."""
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile
from zipfile import ZipFile

import av
from PIL import Image
from playwright.sync_api import sync_playwright
from portraits import URL, ROOT, browser


def verify_movie(data, frames, size, fps):
    with av.open(io.BytesIO(data)) as container:
        stream=container.streams.video[0]
        assert stream.codec_context.name=='h264'
        assert (stream.codec_context.width,stream.codec_context.height)==size
        assert stream.average_rate==fps
        times=[]
        samples=set()
        for f in container.decode(stream):
            times.append(f.time)
            samples.add(f.to_image().resize((32,32)).tobytes())
        print('H.264',size, len(times),'frames',len(samples),'distinct samples',times[-1])
        assert len(times)==frames and len(samples)>=2 and abs(times[-1]-(frames-1)/fps)<.001


def verify_glb(data):
    assert data[:4]==b'glTF'
    doc=json.loads(data[20:20+struct.unpack_from('<I',data,12)[0]])
    with tempfile.TemporaryDirectory(dir=ROOT/'.cache') as folder:
        path=Path(folder)/'model.glb'
        path.write_bytes(data)
        subprocess.run(['node','--input-type=module','-e',"""
        import validator from 'gltf-validator'
        import fs from 'node:fs'
        const report=await validator.validateBytes(new Uint8Array(fs.readFileSync(process.argv[1])),{maxIssues:2000})
        const {numErrors,numWarnings,messages}=report.issues
        console.log('GLB',numErrors,'errors',numWarnings,'warnings')
        if(numErrors||numWarnings){ console.error(messages.filter(m=>m.severity<2).slice(0,6)); process.exitCode=1 }
        """,str(path)],check=True,cwd=ROOT)
    print('GLB meshes',len(doc['meshes']),'animations',len(doc.get('animations',[])))
    return doc


def check(p):
    app=browser(p)
    page=app.new_page(viewport={'width':1366,'height':860},accept_downloads=True)
    page.set_default_timeout(25000)
    failures=[]
    page.on('pageerror',lambda e: failures.append(str(e)))
    page.on('response',lambda r: failures.append((r.status,r.url)) if r.status>=400 else None)
    page.on('console',lambda msg: failures.append(msg.text) if msg.type=='error' else None)
    def get(selector):
        with page.expect_download(timeout=155000) as action:
            page.locator(selector).first.click()
        d=action.value
        assert not d.failure()
        contents=Path(d.path()).read_bytes()
        print(d.suggested_filename,len(contents))
        d.delete()
        return contents
    page.goto(URL+'#profile/hero/1084')
    page.wait_for_selector('#toStudio')
    page.click('#renderExport')
    page.select_option('#fps','15')
    with ZipFile(io.BytesIO(get('#saveJob'))) as archive:
        assert not archive.testzip()
        index=json.loads(archive.read('manifest.json'))
        assert index['code']=='1084' and len(index['icons'])==10
        assert index['functor']['id']=='2540002'
        assert any(a['file'].startswith('art/cg/') for a in index['art'])
        assert 'text/battle-tips.json' in archive.namelist()
        assert 'text/210840101-zh.json' in archive.namelist()
        assert len([n for n in archive.namelist() if n.startswith('textures/')])==26
        for mat in index['materials']:
            for tex in mat['maps']:
                assert archive.read(tex['file']).startswith(b'\x89PNG')
        verify_movie(archive.read(next(n for n in archive.namelist() if n.endswith('.mp4'))),30,(1280,720),15)
        assert len(verify_glb(archive.read(next(n for n in archive.namelist() if n.endswith('.glb'))))['animations'])==1
    page.click('[data-format="jpeg"]')
    page.select_option('#resolution','1080x1080')
    with Image.open(io.BytesIO(get('#saveJob'))) as picture:
        assert picture.format=='JPEG' and picture.size==(1080,1080)
    page.click('[data-format="png"]')
    page.check('#alphaExport')
    with Image.open(io.BytesIO(get('#saveJob'))) as picture:
        assert picture.mode=='RGBA' and picture.getchannel('A').getextrema()==(0,255)
    page.click('[data-format="mp4"]')
    page.select_option('#motion','spin')
    page.select_option('#seconds','2')
    verify_movie(get('#saveJob'),30,(1080,1080),15)
    page.click('[data-format="glb"]')
    page.select_option('#clipScope','all')
    all_clips=page.locator('#clip option').count()-1
    assert len(verify_glb(get('#saveJob'))['animations'])==all_clips
    page.click('#cancelJob')
    page.wait_for_timeout(300)
    assert page.get_attribute('#play','data-icon')=='Pause'
    page.goto(URL+'#archive/cg')
    page.wait_for_selector('.entry.cg')
    page.locator('[data-pick]').nth(0).check()
    page.locator('[data-pick]').nth(1).check()
    page.select_option('#zipType','jpeg')
    with ZipFile(io.BytesIO(get('#zipMedia'))) as z:
        assert len(z.namelist())==2
        for n in z.namelist():
            assert n.endswith('.jpg') and z.read(n).startswith(b'\xff\xd8')
    page.click('#slideshow')
    page.select_option('#hold','1')
    verify_movie(get('#saveJob'),60,(1280,720),30)
    assert not failures,failures
    app.close()
    print('Model package, all clips, stills, orbit, slideshow and JPEG ZIP OK')


if __name__=='__main__':
    with sync_playwright() as runtime:
        check(runtime)
