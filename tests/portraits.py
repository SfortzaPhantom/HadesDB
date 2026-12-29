"""Build optional local previews with WebGL. Requires Playwright and a Chromium browser."""
import argparse
import base64
import os
from pathlib import Path
import subprocess
import urllib.request
import json

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / '.cache' / 'portraits'
URL = os.getenv('HADES_URL', 'http://127.0.0.1:48931/')


def browser(p):
    installed = list((Path(os.getenv('LOCALAPPDATA', '.'))/'ms-playwright').glob('chromium_headless_shell-*/**/chrome-headless-shell.exe'))
    return p.chromium.launch(headless=True, executable_path=str(sorted(installed)[-1]) if installed else None,
                             args=['--enable-unsafe-swiftshader', '--use-angle=swiftshader'])


def generate(limit=0, kind='hero', force=False):
    OUT.mkdir(exist_ok=True, parents=True)
    subprocess.run([ROOT/'node_modules/.bin/esbuild.cmd', 'web/portraits.js', '--bundle',
                    '--global-name=portraits', '--outfile=.cache/portraits.js'],
                   check=True, cwd=ROOT)
    items = json.load(urllib.request.urlopen(URL+'api/catalog'))['entries']
    with sync_playwright() as p:
        instance = browser(p)
        page = instance.new_page()
        page.route('**/preview', lambda r:r.fulfill(status=200,content_type='text/html',body='<html></html>'))
        page.goto(URL+'preview')
        page.on('console', lambda msg: print(msg.text[:600]) if msg.type == 'error' else None)
        page.add_script_tag(path=str(ROOT/'.cache/portraits.js'))
        page.evaluate('()=>{ window.portrait = portraits.createPortraitRenderer() }')
        total = 0
        for item in items:
            if item['kind'] not in kind.split(',') or (limit and total >= limit):
                continue
            key = item['variants'][0]['key']
            target = OUT / (key+'.webp')
            if target.exists() and not force:
                continue
            try:
                data = page.evaluate('''async ([key,kind])=> {
                    const blob=await window.portrait(key,kind)
                    return new Promise(resolve=>{
                        const reader=new FileReader()
                        reader.onload=()=>resolve(reader.result)
                        reader.readAsDataURL(blob)
                    })
                }''',[key,item['kind']])
                target.write_bytes(base64.b64decode(data.split(',')[1]))
                total += 1
                print(total,item['code'],target.stat().st_size,flush=True)
            except Exception as exc:
                print(item['code'],str(exc)[:300],flush=True)
        instance.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit',type=int,default=0)
    parser.add_argument('--kind',default='hero')
    parser.add_argument('--force',action='store_true')
    generate(**vars(parser.parse_args()))
