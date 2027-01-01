"""Pinned vgmstream decoder for HCA playback and export."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import subprocess
from tempfile import TemporaryDirectory, NamedTemporaryFile
from threading import Lock
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

from inventory import CACHE, ROOT

VERSION = 'r2168'
PACKAGES = {
    'win64': '692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229',
    'linux': '2dfdfddda68e0e36e62f20dc050a4e45f4bc3318c7efeadf8a063df646d57c84',
    'mac': '91fb9da354211acf41c3ea5626c003df1562900be90cb84ad3db278165b43dcb',
}
_LOCK = Lock()
_LIMIT = 128 << 20


def _name(kind):
    if kind not in PACKAGES:
        raise ValueError('Unsupported HCA decoder platform.')
    return f'vgmstream-{kind}.zip'


def _valid(path, digest):
    if not path.is_file():
        return False
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest() == digest


def package(kind):
    """Get a verified upstream archive, bundled in releases or downloaded on demand."""
    name = _name(kind)
    digest = PACKAGES[kind]
    folder = CACHE / 'decoders' / 'downloads'
    cached = folder / name
    for path in (ROOT / 'vendor' / name, cached):
        if _valid(path, digest):
            return path
    folder.mkdir(parents=True, exist_ok=True)
    url = f'https://github.com/vgmstream/vgmstream/releases/download/{VERSION}/{name}'
    with NamedTemporaryFile(dir=folder, suffix='.part', delete=False) as file:
        temporary = Path(file.name)
    try:
        if os.name == 'nt':
            env = dict(os.environ, HADES_DECODER_URL=url, HADES_DECODER_OUTPUT=str(temporary))
            command = ('Invoke-WebRequest -UseBasicParsing -Uri $env:HADES_DECODER_URL '
                       '-OutFile $env:HADES_DECODER_OUTPUT -TimeoutSec 120')
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', command],
                           env=env, check=True, timeout=150, creationflags=subprocess.CREATE_NO_WINDOW,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        else:
            with urlopen(url, timeout=120) as response, temporary.open('wb') as file:
                shutil.copyfileobj(response, file, 1 << 20)
        if not _valid(temporary, digest):
            raise ValueError('The HCA decoder archive failed its checksum.')
        temporary.replace(cached)
        return cached
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f'Could not download vgmstream {VERSION}. Place {name} in the vendor folder.') from exc
    finally:
        temporary.unlink(missing_ok=True)


def _platform():
    system = platform.system()
    if system == 'Windows' and platform.machine().lower() in ('amd64', 'x86_64'):
        return 'win64'
    if system == 'Linux' and platform.machine().lower() in ('amd64', 'x86_64'):
        return 'linux'
    if system == 'Darwin':
        return 'mac'
    raise ValueError('No supported HCA decoder for this platform.')


def executable():
    kind = _platform()
    name = 'vgmstream-cli.exe' if kind == 'win64' else 'vgmstream-cli'
    parent = CACHE / 'decoders'
    target = parent / (VERSION + '-' + kind + '-' + PACKAGES[kind][:12])
    with _LOCK:
        if (target / name).is_file():
            return target / name
        archive = package(kind)
        parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=parent) as temp:
            extracted = Path(temp) / 'runtime'
            extracted.mkdir()
            with ZipFile(archive) as source:
                for entry in source.infolist():
                    path = PurePosixPath(entry.filename)
                    if path.is_absolute() or '..' in path.parts or '\\' in entry.filename or ':' in entry.filename:
                        raise ValueError('Invalid HCA decoder archive.')
                source.extractall(extracted)
            if not (extracted / name).is_file():
                raise ValueError('The HCA decoder is missing from its archive.')
            if kind != 'win64':
                (extracted / name).chmod(0o755)
            try:
                extracted.rename(target)
            except OSError:
                if not (target / name).is_file():
                    raise
    return target / name


def decode(file, key, subkey=0):
    """Decode one HCA to PCM16, preserving authored delay and padding."""
    try:
        decoder = executable()
    except (BadZipFile, OSError) as exc:
        raise ValueError('Could not prepare the HCA decoder.') from exc
    CACHE.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=CACHE) as temp:
        folder = Path(temp)
        source, output = folder / 'track.hca', folder / 'track.wav'
        (folder / '.hcakey').write_bytes(key.to_bytes(8, 'big') +
                                         (subkey.to_bytes(2, 'big') if subkey else b''))
        file.seek(0, 2)
        if file.tell() > _LIMIT:
            raise ValueError('The HCA waveform exceeds 128 MiB.')
        file.seek(0)
        with source.open('wb') as out:
            shutil.copyfileobj(file, out, 1 << 20)
        try:
            result = subprocess.run([str(decoder), '-i', '-D', '2', '-W', '1', '-o', str(output), str(source)],
                                    capture_output=True, timeout=300,
                                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('The HCA decoder timed out.') from exc
        if result.returncode or not output.is_file() or not 44 < output.stat().st_size <= _LIMIT:
            raise ValueError('Could not decode the HCA waveform completely.')
        return output.read_bytes()
