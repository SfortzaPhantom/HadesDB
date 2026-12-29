"""Convert a local cutscene to an H.264/AAC MP4 without modifying the cache."""
from contextlib import contextmanager
from fractions import Fraction
from functools import lru_cache
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
from tempfile import TemporaryFile
from threading import Lock

import av

from inventory import CACHE, ROOT


_CONVERSION = Lock()
_FORMATS = 'usm,ivf,matroska,webm,mov,mp4,m4a,3gp,3g2,mj2'
_EXTENSIONS = ('.mp4', '.webm', '.mkv', '.ivf', '.usm')


def media_slot(inv, key, folder):
    """Region/build-specific private overrides use the manifest key, never a client filename."""
    region, build = getattr(inv, 'region', 'global'), str(getattr(inv, 'build', 0))
    if (region not in ('cn', 'global') or not re.fullmatch('[0-9]+', build)
            or not re.fullmatch('[a-f0-9]{32}', key) or key not in inv.entries):
        raise KeyError('Invalid media identifier.')
    result = folder / region / build / key
    if result.resolve() != folder.parent.resolve() / folder.name / region / build / key:
        raise ValueError('Unsafe media directory.')
    return result


def movie_source(inv, key):
    """Prefer a playable local copy identified by the manifest path or cache key."""
    logical = inv.names.get(key, '')
    if (key not in inv.entries or not re.fullmatch('[a-f0-9]{32}', key)
            or not logical.lower().endswith('.usm')):
        raise KeyError('Unknown cutscene')
    name = PurePosixPath(logical)
    if name.is_absolute() or '..' in name.parts or ':' in logical or '\\' in logical:
        raise ValueError('Invalid cutscene name')
    original = inv.asset_path(key)
    slot = media_slot(inv, key, ROOT / 'movies')
    for folder, relative in ((slot.parent, key), (slot.parent, name), (ROOT / 'movies', name),
                             (inv.base, name), (original.parent, key)):
        if not folder.is_dir():
            continue
        base = folder.resolve()
        for extension in _EXTENSIONS:
            path = (folder / relative).with_suffix(extension)
            if path.is_file() and path.resolve().is_relative_to(base):
                return path
    return original


def source_kind(inv, key):
    suffix = movie_source(inv, key).suffix
    return 'USM' if suffix == '.ys' else suffix[1:].upper()


def _ivf_packet(packet):
    """The USM demuxer keeps the IVF file and per-frame headers in VP9 packets."""
    data = memoryview(packet)
    if data[:4] == b'DKIF':
        if len(data) < 32 or data[4:12] != b'\x00\x00 \x00VP90':
            raise ValueError('Unsupported VP9 header in this USM.')
        data = data[32:]
    if len(data) < 12 or struct.unpack_from('<I', data)[0] != len(data) - 12:
        raise ValueError('Incomplete VP9 frame in this USM.')
    frame = av.Packet(data[12:])
    frame.pts = packet.pts
    frame.dts = packet.dts
    frame.time_base = packet.time_base
    return frame


def _transcode(source, output, reserve_bytes):
    if not source.streams.video:
        raise ValueError('This cutscene contains no readable video track.')
    video = source.streams.video[0]
    width, height = video.cctx.width, video.cctx.height
    rate = video.average_rate or video.guessed_rate
    if not rate or not 0 < rate <= 120 or min(width, height) < 2 or width * height > 4096 * 2160:
        raise ValueError('Unsupported video dimensions or frame rate.')
    video.cctx.thread_count = 2
    target = output.add_stream('libx264', rate=rate)
    target.cctx.width, target.cctx.height = width, height
    target.cctx.pix_fmt = 'yuv420p' if width % 2 == height % 2 == 0 else 'yuv444p'
    target.cctx.time_base = Fraction(video.time_base)
    target.cctx.thread_count = 3
    target.cctx.options = {'crf': '18', 'preset': 'veryfast'}

    streams = {video.index: target}
    samples = {}
    for track in source.streams.audio:
        samples[track.index] = 0
        sound = output.add_stream('aac', rate=48000)
        sound.cctx.layout = 'mono' if track.cctx.channels == 1 else 'stereo'
        sound.cctx.bit_rate = 160000
        if track.language:
            sound.metadata['language'] = track.language
        streams[track.index] = sound

    framed = source.format.name == 'usm' and video.cctx.name == 'vp9'
    origin = Fraction(source.start_time or 0, av.time_base)
    count = 0
    for packet in source.demux(video, *source.streams.audio):
        stream = packet.stream
        if stream == video and framed and packet.size:
            packet = _ivf_packet(packet)
        for frame in stream.decode(packet):
            if frame.is_corrupt:
                raise ValueError('The movie contains a damaged frame. Try another local copy.')
            if frame.pts is not None and frame.time_base:
                frame.pts -= round(origin / frame.time_base)
            if stream == video:
                if count % 60 == 0 and shutil.disk_usage(CACHE).free < reserve_bytes:
                    raise OSError('Insufficient temporary disk space to convert the movie.')
                count += 1
            else:
                if not frame.samples:
                    continue
                samples[stream.index] += frame.samples
            for encoded in streams[stream.index].encode(frame):
                output.mux(encoded)
    if not count or video.frames and count != video.frames:
        raise ValueError(f'Incomplete video. Decoded {count} of {video.frames or "unknown"} frames.')
    for track in source.streams.audio:
        expected = round(track.duration * track.time_base * track.cctx.sample_rate) if track.duration else 0
        decoded = samples[track.index]
        if not decoded or (source.format.name == 'usm' and decoded + 31 < expected):
            raise ValueError(f'Incomplete audio track. Decoded {decoded} of {expected or "unknown"} samples.')
    for destination in streams.values():
        for encoded in destination.encode():
            output.mux(encoded)


@contextmanager
def convert_movie(path, *, reserve_bytes=256 << 20):
    """Yield a complete, seekable temporary file. Discard all failed or partial output."""
    CACHE.mkdir(exist_ok=True)
    with TemporaryFile(dir=CACHE) as result:
        if not _CONVERSION.acquire(blocking=False):
            raise ValueError('Another cutscene is being converted. Please try again shortly.')
        try:
            with Path(path).open('rb') as file:
                with av.open(file, options={'format_whitelist': _FORMATS, 'protocol_whitelist': ''}) as source:
                    with av.open(result, mode='w', format='mp4') as output:
                        _transcode(source, output, reserve_bytes)
        except av.error.FFmpegError as exc:
            raise ValueError('FFmpeg could not decode this cutscene completely. '
                             'Use a readable local copy or download the original USM.') from exc
        finally:
            _CONVERSION.release()
        result.seek(0)
        yield result


@lru_cache(maxsize=128)
def _validate_import(path, size, stamp, inode):
    """Validate all streams of a private MP4 once per file revision."""
    try:
        with path.open('rb') as file, av.open(file, options={
            'format_whitelist': 'mov,mp4,m4a,3gp,3g2,mj2', 'protocol_whitelist': ''
        }) as source:
            if len(source.streams.video) != 1 or len(source.streams) != 1 + len(source.streams.audio):
                raise ValueError('Expected one video stream and optional audio.')
            video = source.streams.video[0]
            if (video.cctx.name != 'h264' or not video.frames
                    or any(track.cctx.name != 'aac' for track in source.streams.audio)):
                raise ValueError('Expected H.264 and AAC in the imported MP4.')
            video.cctx.thread_count = 2
            counts = {s.index: 0 for s in source.streams}
            for packet in source.demux():
                for frame in packet.decode():
                    if frame.is_corrupt:
                        raise ValueError('Damaged MP4 frame.')
                    counts[packet.stream.index] += 1 if packet.stream == video else frame.samples
            if counts[video.index] != video.frames:
                raise ValueError('Incomplete MP4 video stream.')
            for track in source.streams.audio:
                duration = (track.duration or 0) * track.time_base
                if not counts[track.index] or counts[track.index] + 1024 < duration * track.cctx.sample_rate:
                    raise ValueError('Incomplete MP4 audio stream.')
    except av.error.FFmpegError as exc:
        raise ValueError('This imported MP4 cannot be decoded completely.') from exc


def validate_import(path):
    stat = path.stat()
    _validate_import(path, stat.st_size, stat.st_mtime_ns, stat.st_ino)


@contextmanager
def play_movie(inv, key, *, reserve_bytes=256 << 20):
    """Reuse a verified import without an extra lossy transcode on every preview."""
    path = movie_source(inv, key)
    if path == media_slot(inv, key, ROOT / 'movies').with_suffix('.mp4'):
        validate_import(path)
        with path.open('rb') as file:
            yield file
    else:
        with convert_movie(path, reserve_bytes=reserve_bytes) as result:
            yield result
