"""Retrieve only matching full-size Global background/loading textures on demand."""
import hashlib
from pathlib import Path
import re
import shutil
import tempfile
from threading import Lock
from urllib.request import build_opener, HTTPRedirectHandler

from inventory import CACHE, inspect

_BASE = 'https://skzy-us-download.aethergazer.com/pc/resources/'
_PATH = re.compile(r'comsingle/textureconfig/(?:background|loading)/[\w$@.-]+\.ys')
_locks = [Lock() for _ in range(8)]


class _Direct(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def offer(inv):
    """The latest selected manifest is authoritative. Never substitute by stem."""
    if inv.region != 'global':
        return
    for name, (key, size) in inv.art_candidates.items():
        if name not in inv.paths and _PATH.fullmatch(name) and 0 < size <= 64 << 20:
            inv.art_paths[name] = key
            inv.art_sizes[key] = size


def folder(inv):
    return CACHE / 'art' / 'global' / str(int(inv.build))


def ensure(inv, key):
    size = inv.art_sizes[key]
    if not re.fullmatch('[a-f0-9]{32}', key) or inv.region != 'global':
        raise ValueError('Unknown art key.')
    root = folder(inv)
    root.mkdir(exist_ok=True, parents=True)
    target = root / (key+'.ys')
    with _locks[int(key[:2], 16) % len(_locks)]:
        if target.is_file() and target.stat().st_size == size and key in inv.art_ready:
            return target
        if target.is_file() and target.stat().st_size == size:
            with target.open('rb') as f:
                if hashlib.file_digest(f, 'md5').hexdigest() == key:
                    return register(inv, key, target)
        if shutil.disk_usage(root).free < size + (256 << 20):
            raise OSError('Not enough space to cache full-size artwork.')
        with tempfile.NamedTemporaryFile(dir=root, suffix='.part', delete_on_close=False) as tmp:
            with build_opener(_Direct).open(_BASE+key+'.ys', timeout=15) as response:
                if response.status != 200 or int(response.headers.get('Content-Length',size)) != size:
                    raise ValueError('Unexpected Global image size.')
                data = response.read(size+1)
            if len(data) != size or hashlib.md5(data, usedforsecurity=False).hexdigest() != key:
                raise ValueError('Global image does not match the manifest.')
            tmp.write(data)
            tmp.close()
            check(Path(tmp.name))
            Path(tmp.name).replace(target)
        return register(inv, key, target)


def check(path):
    item = inspect(path)
    if not item.get('complete') or item.get('counts', {}).get('28') != 1:
        raise ValueError('This download is not a single complete texture.')
    return item


def register(inv, key, path):
    item = check(path)
    item['stamp'] = [path.stat().st_size, path.stat().st_mtime_ns]
    inv.art_ready[key] = item
    return path
