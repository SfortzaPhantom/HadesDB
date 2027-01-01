"""Private file conversions for the local Hades reader."""
from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory, TemporaryFile
from threading import BoundedSemaphore
from zipfile import ZIP_STORED, ZipFile

import av

import audio_media
from archive import safe_name
from cutscene_export import convert_movie, validate_import

FORMATS = {'wav': 'audio/wav', 'flac': 'audio/flac', 'mp3': 'audio/mpeg',
           'mp4': 'video/mp4', 'zip': 'application/zip'}
_LIMIT = 1024 << 20
_JOBS = BoundedSemaphore(2)


def encode_sound(wav, target):
    """Transcode already checked PCM. Keep the original sample rate for FLAC."""
    if target == 'wav':
        return wav
    result = BytesIO()
    with av.open(BytesIO(wav), format='wav') as source, av.open(result, 'w', format=target) as out:
        track = source.streams.audio[0]
        rate = track.cctx.sample_rate
        if target == 'mp3':
            rate = min((8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000),
                       key=lambda n: abs(n - rate))
        expected = track.duration * track.time_base * rate
        stream = out.add_stream('libmp3lame' if target == 'mp3' else 'flac', rate=rate)
        stream.cctx.layout = 'mono' if track.cctx.channels == 1 else 'stereo'
        if target == 'mp3':
            stream.cctx.bit_rate = 256000 if rate >= 32000 else 96000
        for frame in source.decode(track):
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    data = result.getvalue()
    with av.open(BytesIO(data), format=target) as check:
        samples = sum(frame.samples for frame in check.decode(audio=0))
        if not samples or abs(samples - expected) > (1152 if target == 'mp3' else 0):
            raise ValueError('The output audio is incomplete.')
    return data


def write_bank(output, tracks, target, decode=None):
    manifest = []
    with ZipFile(output, 'w', compression=ZIP_STORED) as archive:
        for index, track in enumerate(tracks):
            meta = dict(track.metadata, id=index)
            manifest.append(meta)
            try:
                wav = decode(index) if decode else audio_media._decode(track)
                payload = encode_sound(wav, target)
            except (ValueError, av.error.FFmpegError) as error:
                meta['error'] = str(error)
                continue
            if output.tell() + len(payload) > _LIMIT:
                raise ValueError('This bank exceeds the 1 GiB export limit. Select individual tracks.')
            name = f"{index:04d}-{safe_name(meta['name'])}.{target}"
            archive.writestr(name, payload)
            meta['file'] = name
        if not any('file' in item for item in manifest):
            raise ValueError(manifest[0]['error'] if manifest else 'The bank has no tracks.')
        archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))


def copy_source(source, path, length):
    with path.open('xb') as file:
        while length:
            block = source.read(min(length, 256 << 10))
            if not block:
                raise ValueError('Incomplete upload.')
            file.write(block)
            length -= len(block)


@contextmanager
def game_bank(inv, key, target):
    """Export the selected installation's waves, including validated local attachments."""
    if target not in ('wav', 'flac', 'mp3'):
        raise ValueError('Unsupported output format.')
    if not _JOBS.acquire(blocking=False):
        raise ValueError('Both conversion slots are busy. Try again shortly.')
    try:
        import media_cache
        tracks, fields = audio_media._tracks(inv, key)
        if not tracks:
            raise ValueError(fields.get('audioError', 'No tracks.'))
        with TemporaryFile() as output:
            write_bank(output, tracks, target, lambda index: media_cache.sound(inv, key, index).read_bytes())
            output.seek(0)
            yield output
    finally:
        _JOBS.release()


@contextmanager
def convert(source, size, target, *, bank=False, companion_size=0, track=0, inv=None, filename=''):
    """Consume only the uploaded bytes. Output and scratch files live for one request."""
    if target not in ('wav', 'flac', 'mp3', 'mp4') or bank and target == 'mp4':
        raise ValueError('Unsupported output format.')
    if not 0 <= companion_size < size <= _LIMIT or companion_size and not bank:
        raise ValueError('Choose a non-empty source up to 1 GiB.')
    if not _JOBS.acquire(blocking=False):
        raise ValueError('Both conversion slots are busy. Try again shortly.')
    try:
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            path = folder / 'source'
            copy_source(source, path, size - companion_size)
            companion = None
            if companion_size:
                companion = folder / 'companion'
                copy_source(source, companion, companion_size)
            if target == 'mp4':
                with convert_movie(path) as output:
                    # Check the final container and every output stream before serving it.
                    verified = folder / 'movie.mp4'
                    with verified.open('xb') as file:
                        shutil.copyfileobj(output, file)
                    validate_import(verified)
                    with verified.open('rb') as file:
                        yield file, target
            elif bank:
                if companion is None:
                    companion = audio_media.installed_companion(path, filename, inv)
                with TemporaryFile() as output:
                    write_bank(output, audio_media.standalone_bank(path, companion), target)
                    output.seek(0)
                    yield output, 'zip'
            else:
                with path.open('rb') as file:
                    is_usm = file.read(4) == b'CRID'
                    file.seek(0)
                    wav = audio_media.usm_pcm(path, track) if is_usm else audio_media._pcm(file, track)
                yield BytesIO(encode_sound(wav, target)), target
    except (av.error.FFmpegError, struct.error, IndexError, TypeError) as error:
        raise ValueError('Incomplete or unsupported media stream.') from error
    finally:
        _JOBS.release()
