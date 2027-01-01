"""Build Hades-Local.zip and Hades-Server.zip after npm run netlify.

Run with the project's Windows Python 3.12 venv and PyInstaller 6.22.3.
Pass --runtime-only to prepare the cached executable without making a ZIP.
"""
import argparse
import hashlib
from importlib.metadata import distributions
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from . import github_release as source
else:
    import github_release as source

ROOT = source.ROOT
DIST = ROOT / 'dist'
CACHE = ROOT / '.cache' / 'portable'
CLIENT = {'app.js', 'app.css', 'config.js', 'logo.svg', 'index.html'}
OPTIONS = [
    '--name', 'Hades', '--onedir', '--console', '--noupx', '--noconfirm',
    '--collect-data', 'UnityPy', '--collect-data', 'archspec',
    '--hidden-import', 'tkinter.filedialog', '--hidden-import', 'av',
    # UnityPy.export imports its audio converter when decoding textures too.
    '--collect-binaries', 'fmod_toolkit',
]


def backend():
    return {f.name: f.read_bytes() for f in sorted(ROOT.glob('*.py'))}


def build_id(sources):
    """Cache only the interpreter and Python code. Re-read all other inputs."""
    digest = hashlib.sha256(sys.version.encode())
    digest.update(str(sys.executable).encode())
    digest.update(json.dumps(OPTIONS).encode())
    for package in sorted(f'{d.name}=={d.version}' for d in distributions()):
        digest.update(package.encode())
    for name, data in sources.items():
        digest.update(name.encode())
        digest.update(data)
    return digest.hexdigest()[:16]


def runtime():
    CACHE.mkdir(parents=True, exist_ok=True)
    sources = backend()
    build = CACHE / build_id(sources)
    files = build / 'files.json'
    if not files.is_file():
        with TemporaryDirectory(dir=CACHE) as scratch:
            staging = Path(scratch)
            for name, data in sources.items():
                (staging / name).write_bytes(data)
            subprocess.run([sys.executable, '-m', 'PyInstaller', *OPTIONS,
                            '--specpath', scratch, '--workpath', str(staging / 'work'),
                            '--distpath', str(staging / 'dist'), str(staging / 'server.py')],
                           cwd=staging, check=True)
            app = staging / 'dist' / 'Hades'
            entries = sorted(p.relative_to(app).as_posix() for p in app.rglob('*') if p.is_file())
            app.rename(build)
            files.write_text(json.dumps(entries), encoding='utf-8')
    names = json.loads(files.read_bytes())
    if any((name != 'Hades.exe' and not name.startswith('_internal/'))
           or '..' in Path(name).parts or '\\' in name or ':' in name for name in names):
        raise ValueError('Invalid cached runtime file list')
    for pattern in ('Hades.exe', '_internal/UnityPy/resources/lzma.tpk',
                    '_internal/av.libs/avcodec-*.dll', '_internal/_tkinter.pyd',
                    '_internal/fmod_toolkit/libfmod/Windows/*/fmod.dll'):
        if not any(build.glob(pattern)):
            raise RuntimeError(f'Missing {pattern} in {build}')
    print(f'Windows runtime {build}', flush=True)
    return {name: build / name for name in names}


def licenses(local):
    files = {}
    for dep in ('three', 'lucide', 'mp4-muxer', '@fontsource-variable/manrope',
                '@fontsource/ibm-plex-mono'):
        files['licenses/' + dep + '/LICENSE'] = ROOT / 'node_modules' / dep / 'LICENSE'
    if local:
        python = Path(sys.base_prefix)
        files['licenses/Python/LICENSE.txt'] = python / 'LICENSE.txt'
        for path in (python / 'tcl').glob('*/license.terms'):
            files['licenses/' + path.parent.name + '/' + path.name] = path
        included = {'UnityPy', 'archspec', 'astc-encoder-py', 'attrs', 'av', 'brotli', 'etcpak',
                    'fmod_toolkit', 'fsspec', 'lz4', 'numpy', 'packaging', 'pillow', 'pyfmodex',
                    'pyinstaller', 'pyinstaller-hooks-contrib', 'setuptools', 'texture2ddecoder',
                    'tpk_ar'}
        for dep in distributions():
            if dep.name not in included:
                continue
            for entry in dep.files or ():
                if (len(entry.parts) >= 2 and entry.parts[0].endswith('.dist-info')
                        and entry.parts[1].lower().startswith('license') and '..' not in entry.parts):
                    name = '/'.join(entry.parts[1:])
                    files[f'licenses/{dep.name}-{dep.version}/{name}'] = Path(dep.locate_file(entry))
    return files


def client():
    with ZipFile(DIST / 'Hades-Netlify.zip') as archive:
        names = archive.namelist()
        if len(set(names)) != len(names) or not CLIENT.issubset(names):
            raise ValueError('Missing or duplicated client files. Run npm run netlify.')
        files = {}
        for name in names:
            if name in ('_headers', 'config.js'):
                continue
            if name not in CLIENT and not re.fullmatch(r'[\w-]+\.woff2', name):
                raise ValueError(f'Unexpected file in client ZIP: {name}')
            payload = archive.read(name)
            if payload != (ROOT / 'public' / name).read_bytes():
                raise ValueError(f'Outdated {name}. Run npm run netlify.')
            files[name] = payload
        return files


def write_zip(name, files):
    target = DIST / name
    with NamedTemporaryFile(dir=DIST, suffix='.part', delete_on_close=False) as tmp:
        tmp.close()
        with ZipFile(tmp.name, 'w') as archive:
            for path, data in sorted(files.items()):
                if isinstance(data, Path):
                    if data.resolve() != data:
                        raise ValueError(f'Linked input refused: {data}')
                    data = data.read_bytes()
                archive.writestr(ZipInfo(path), data, compress_type=ZIP_DEFLATED, compresslevel=6)
        with ZipFile(tmp.name) as archive:
            if archive.testzip() is not None:
                raise ValueError(f'Invalid archive {name}')
        Path(tmp.name).replace(target)
    print(f'{name} = {len(files)} files, {target.stat().st_size} bytes')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--runtime-only', action='store_true')
    group.add_argument('--server-only', action='store_true')
    args = parser.parse_args()
    if args.runtime_only:
        runtime()
        return
    assets = client()
    sys.path.insert(0, str(ROOT))
    from hca_runtime import package
    decoder = package('win64')
    local_config = (ROOT / 'public/config.js').read_bytes()
    if local_config.splitlines()[-1].strip() != b'window.HADES_CDN = null':
        raise ValueError('Restore the local API default in public/config.js.')
    if not args.server_only:
        files = runtime()
        if files['Hades.exe'].parent.name != build_id(backend()):
            raise RuntimeError('Python sources changed during the build. Run again.')
        files.update(licenses(True))
        files['vendor/' + decoder.name] = decoder
        files.update({name: ROOT / name for name in source.REFERENCES})
        files.update({'public/' + name: data for name, data in assets.items()})
        files['public/config.js'] = local_config
        for name in source.FILES:
            if name in ('README.md', 'AGENTS.md') or name.startswith('docs/') or name.endswith('/README.md'):
                files[name] = ROOT / name
        write_zip('Hades-Local.zip', files)
    files = {name: ROOT / name for name in source.FILES}
    files.update(licenses(False))
    files['vendor/' + decoder.name] = decoder
    files.update({'client/' + name: data for name, data in assets.items()})
    files['client/config.js'] = b'window.HADES_CDN = "/"\n'
    write_zip('Hades-Server.zip', files)


if __name__ == '__main__':
    main()
