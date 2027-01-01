"""Private, revision-aware cache of decoded previews and downloads."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from threading import Lock

import audio_media
import cri_keys
from cutscene_export import movie_source, play_movie
from inventory import CACHE

# Change this when decoding or output settings change.
REVISION = 3
_LOCKS = tuple(Lock() for _ in range(128))


def _stamp(path):
    path = Path(path).resolve()
    stat = path.stat()
    return str(path), stat.st_size, stat.st_mtime_ns


def _target(inv, kind, key, dependencies):
    identity = (REVISION, inv.region, str(inv.build), kind, key, dependencies)
    digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()
    folder = CACHE / 'decoded' / inv.region / str(inv.build)
    return folder / (digest + ('.mp4' if kind == 'movie' else '.wav'))


def _produce(target, dependencies, get_dependencies, writer):
    lock = _LOCKS[int(target.stem[:8], 16) % len(_LOCKS)]
    with lock:
        if target.is_file() and target.stat().st_size:
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(target.parent).free < 256 << 20:
            raise OSError('Insufficient disk space for the decoded media cache.')
        with NamedTemporaryFile(dir=target.parent, suffix='.part', delete=False) as temporary:
            path = Path(temporary.name)
            try:
                writer(temporary)
                temporary.flush()
                if not temporary.tell() or get_dependencies() != dependencies:
                    raise ValueError('The source changed during conversion. Try again.')
                temporary.close()
                path.replace(target)
            finally:
                temporary.close()
                path.unlink(missing_ok=True)
    return target


def movie(inv, key):
    with cri_keys.installation(inv):
        return _movie(inv, key)


def _movie(inv, key):
    def dependencies():
        return _stamp(movie_source(inv, key)), audio_media.hca_key()

    stamps = dependencies()
    target = _target(inv, 'movie', key, stamps)

    def write(output):
        with play_movie(inv, key) as source:
            shutil.copyfileobj(source, output, length=1 << 20)

    return _produce(target, stamps, dependencies, write)


def sound(inv, key, index):
    with cri_keys.installation(inv):
        return _sound(inv, key, index)


def _sound(inv, key, index):
    def dependencies():
        track = audio_media._select(inv, key, index)
        return (_stamp(track.path), track.offset, track.length, track.stream, track.subkey, audio_media.hca_key(),
                track.metadata.get('error'))

    stamps = dependencies()
    target = _target(inv, 'audio', (key, index), stamps)

    def write(output):
        output.write(audio_media.convert_audio(inv, key, index))

    return _produce(target, stamps, dependencies, write)
