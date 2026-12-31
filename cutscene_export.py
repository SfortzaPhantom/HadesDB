"""Convert a local cutscene to an H.264/AAC MP4 without modifying the cache."""
from contextlib import ExitStack, contextmanager
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from heapq import merge
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
from tempfile import TemporaryFile
from threading import BoundedSemaphore

import av
import numpy as np

from inventory import CACHE, ROOT


_CONVERSION = BoundedSemaphore(1)
_FORMATS = 'usm,ivf,matroska,webm,mov,mp4,m4a,3gp,3g2,mj2'
_EXTENSIONS = ('.mp4', '.webm', '.mkv', '.ivf', '.usm')


def _usm_keys(key_num):
    """Expand a CRI 64-bit key into the USM video and audio masks."""
    c = key_num.to_bytes(8, 'little')
    k = bytearray(32)
    k[0:3] = c[0:3]
    k[3] = (c[3] - 0x34) & 255
    k[4] = (c[4] + 0xf9) & 255
    k[5] = c[5] ^ 0x13
    k[6] = (c[6] + 0x61) & 255
    k[7] = k[0] ^ 255
    k[8] = (k[1] + k[2]) & 255
    k[9] = (k[1] - k[7]) & 255
    k[10] = k[2] ^ 255
    k[11] = k[1] ^ 255
    k[12] = (k[11] + k[9]) & 255
    k[13] = (k[8] - k[3]) & 255
    k[14] = k[13] ^ 255
    k[15] = (k[10] - k[11]) & 255
    k[16] = (k[8] - k[15]) & 255
    k[17] = k[16] ^ k[7]
    k[18] = k[15] ^ 255
    k[19] = k[3] ^ 0x10
    k[20] = (k[4] - 0x32) & 255
    k[21] = (k[5] + 0xed) & 255
    k[22] = k[6] ^ 0xf3
    k[23] = (k[19] - k[15]) & 255
    k[24] = (k[21] + k[7]) & 255
    k[25] = (0x21 - k[19]) & 255
    k[26] = k[20] ^ k[23]
    k[27] = (k[22] * 2) & 255
    k[28] = (k[23] + 0x44) & 255
    k[29] = (k[3] + k[4]) & 255
    k[30] = (k[5] - k[22]) & 255
    k[31] = k[29] ^ k[19]
    video = bytes(k) + bytes(v ^ 255 for v in k)
    audio = bytes(b'URUC'[(i >> 1) % 4] if i & 1 else k[i] ^ 255 for i in range(32))
    return video, audio


def usm_key_fingerprint():
    """Private cache discriminator for the configured CRI key."""
    from audio_media import hca_key
    return sha256(b'CRI-USM\0' + hca_key().to_bytes(8, 'little')).hexdigest()


def _decrypt_usm_video(payload, key):
    """Decrypt one CRI Sofdec video payload, including any IVF frame header.

    Algorithm documented in WannaCRI (MIT), wannacri/usm/tools.py.
    """
    data = bytearray(payload)
    if len(data) < 0x240:
        return bytes(data)
    # Each of the 32 byte lanes has an independent rolling XOR. Accumulating
    # whole lanes avoids a Python loop over every byte of a large movie.
    tail = np.frombuffer(data, dtype=np.uint8, offset=0x140)
    length = len(tail)
    lanes = np.zeros(((length + 31) // 32, 32), dtype=np.uint8)
    lanes.flat[:length] = tail
    np.bitwise_xor.accumulate(lanes, axis=0, out=lanes)
    lanes[::2] ^= np.frombuffer(key[32:], dtype=np.uint8)
    tail[:] = lanes.ravel()[:length]
    mask = np.bitwise_xor.accumulate(tail[:256].reshape(8, 32), axis=0)
    mask ^= np.frombuffer(key[:32], dtype=np.uint8)
    np.frombuffer(data, dtype=np.uint8, count=256, offset=0x40)[:] ^= mask.ravel()
    return bytes(data)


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


def _packet_with_data(packet, data):
    result = av.Packet(data)
    result.pts, result.dts, result.time_base = packet.pts, packet.dts, packet.time_base
    return result


def _usm_encrypted(path):
    """Probe clear VP9 before applying the CRI cipher. USM has no reliable flag.

    The first 64 bytes stay clear, and packets shorter than 0x240 are unchanged.
    Decoding through the first longer packet distinguishes ordinary clear files
    from encrypted ones without assuming every USM uses encryption.
    """
    with Path(path).open('rb') as file, av.open(file, format='usm') as source:
        if not source.streams.video:
            raise ValueError('This cutscene contains no readable video track.')
        video = source.streams.video[0]
        if video.cctx.name != 'vp9':
            return False
        video.cctx.thread_count = 1
        for packet in source.demux(video):
            if not packet.size:
                continue
            try:
                frames = video.decode(_ivf_packet(packet))
                if any(frame.is_corrupt for frame in frames):
                    return True
            except av.error.FFmpegError:
                return True
            if packet.size >= 0x240 and frames:
                return False
    return False


def _usm_audio_chunks(path):
    """Yield the original @SFA payload boundaries required by the CRI cipher.

    FFmpeg's USM demuxer splits ADX into codec blocks and loses these boundaries.
    """
    header = struct.Struct('>4sIHHB2xB')
    with Path(path).open('rb') as file:
        size = file.seek(0, 2)
        file.seek(0)
        while file.tell() < size:
            start = file.tell()
            raw = file.read(24)
            if len(raw) != 24:
                raise ValueError('Incomplete USM chunk header.')
            kind, length, skip, padding, channel, role = header.unpack_from(raw)
            end = start + 8 + length
            if length < 16 or end > size or skip < 16 or skip + padding > length:
                raise ValueError('Invalid or incomplete USM chunk.')
            if kind == b'@SFA' and role == 0:
                count = length - skip - padding
                if count > 64 << 20:
                    raise ValueError('USM audio chunk is too large.')
                file.seek(start + 8 + skip)
                data = file.read(count)
                if len(data) != count:
                    raise ValueError('Incomplete USM audio chunk.')
                if data:
                    yield channel, data
            file.seek(end)


def _adx_cipher_score(data, position, header_size, block_size, channels, audio_key):
    """Compare valid ADX scale fields before and after the USM XOR mask."""
    stride = block_size * channels
    begin = max(0x140, header_size - position, 0)
    begin += (header_size - position - begin) % stride
    raw_score = decrypted_score = count = 0
    for offset in range(begin, len(data) - stride + 1, stride):
        for ch in range(channels):
            i = offset + ch * block_size
            raw = data[i]
            raw_score += raw < 0x20
            decrypted_score += (raw ^ audio_key[i % 32]) < 0x20
            count += 1
        if count >= 64:
            break
    return raw_score, decrypted_score, count


def _decrypt_usm_audio(data, key):
    result = bytearray(data)
    if len(result) > 0x140:
        tail = np.frombuffer(result, dtype=np.uint8, offset=0x140)
        tail[:] ^= np.resize(np.frombuffer(key, dtype=np.uint8), len(tail))
    return result


@contextmanager
def _usm_audio_files(path, audio_key, video_encrypted):
    """Extract each audio channel to a private temporary file, restoring CRI XOR.

    ADX scale fields distinguish clear and scrambled audio independently for each
    channel. HCA is handled with the same container cipher as the video.
    """
    with ExitStack() as stack:
        tracks = {}
        for channel, data in _usm_audio_chunks(path):
            if channel not in tracks:
                file = stack.enter_context(TemporaryFile(dir=CACHE))
                adx = None
                if data[:2] == b'\x80\x00' and len(data) >= 8:
                    header_size = int.from_bytes(data[2:4], 'big') + 4
                    block_size, channels = data[5], data[7]
                    if not (8 <= header_size <= len(data) and 2 <= block_size <= 64
                            and 1 <= channels <= 8):
                        raise ValueError('Invalid ADX header in this USM.')
                    adx = (header_size, block_size, channels)
                tracks[channel] = dict(file=file, adx=adx, encrypted=None, pending=[], position=0)
            track = tracks[channel]
            if track['encrypted'] is None:
                track['pending'].append((track['position'], data))
                if track['adx']:
                    raw, decrypted, count = _adx_cipher_score(data, track['position'], *track['adx'], audio_key)
                else:
                    raw = decrypted = count = 0
                if count >= 8:
                    if max(raw, decrypted) < count * .75:
                        raise ValueError('USM audio is damaged or the CRI key is incorrect.')
                    track['encrypted'] = decrypted > raw + count * .15
                elif len(track['pending']) >= 4:
                    track['encrypted'] = video_encrypted
                if track['encrypted'] is not None:
                    for _, pending in track['pending']:
                        track['file'].write(_decrypt_usm_audio(pending, audio_key) if track['encrypted'] else pending)
                    track['pending'].clear()
            else:
                track['file'].write(_decrypt_usm_audio(data, audio_key) if track['encrypted'] else data)
            track['position'] += len(data)
        files = []
        for channel, track in sorted(tracks.items()):
            if track['encrypted'] is None:
                for _, pending in track['pending']:
                    track['file'].write(_decrypt_usm_audio(pending, audio_key) if video_encrypted else pending)
            track['file'].seek(0)
            files.append((channel, track['file']))
        yield files


def _usm_video_frames(source, video, key):
    video.cctx.thread_count = 2
    origin = Fraction(source.start_time or 0, av.time_base)
    for packet in source.demux(video):
        if packet.size:
            if key is not None:
                packet = _packet_with_data(packet, _decrypt_usm_video(bytes(packet), key))
            if video.cctx.name == 'vp9':
                packet = _ivf_packet(packet)
        for frame in video.decode(packet):
            if frame.is_corrupt:
                raise ValueError('The movie contains a damaged video frame or the CRI key is incorrect.')
            if frame.pts is not None and frame.time_base:
                frame.pts -= round(origin / frame.time_base)
            yield (frame.pts * frame.time_base if frame.pts is not None else Fraction(0), 0, frame)


def _usm_sound_frames(source, index, expected=None):
    origin = Fraction(source.start_time or 0, av.time_base)
    samples = 0
    for frame in source.decode(audio=0):
        if frame.is_corrupt:
            raise ValueError('The movie contains a damaged audio frame or the CRI key is incorrect.')
        if frame.pts is not None and frame.time_base:
            frame.pts -= round(origin / frame.time_base)
        samples += frame.samples
        yield (frame.pts * frame.time_base if frame.pts is not None else Fraction(0), index, frame)
        if expected is not None and samples >= expected:
            break


def _transcode_usm(path, source, output, reserve_bytes):
    from audio_media import hca_key, _pcm
    video_key, audio_key = _usm_keys(hca_key())
    encrypted = _usm_encrypted(path)
    if not source.streams.video:
        raise ValueError('This cutscene contains no readable video track.')
    video = source.streams.video[0]
    width, height = video.cctx.width, video.cctx.height
    rate = video.average_rate or video.guessed_rate
    if not rate or not 0 < rate <= 120 or min(width, height) < 2 or width * height > 4096 * 2160:
        raise ValueError('Unsupported video dimensions or frame rate.')

    with ExitStack() as stack:
        files = stack.enter_context(_usm_audio_files(path, audio_key, encrypted))
        if len(files) != len(source.streams.audio):
            raise ValueError('The USM is missing one or more audio tracks.')
        sounds, expected_audio = [], []
        for channel, file in files:
            header = file.read(32)
            file.seek(0)
            magic = header[:4]
            fmt = 'adx' if magic[:2] == b'\x80\x00' else 'hca' if bytes(x & 0x7f for x in magic[:3]) == b'HCA' else None
            if not fmt:
                raise ValueError(f'Unsupported USM audio codec in channel {channel}.')
            if fmt == 'hca':
                file = stack.enter_context(BytesIO(_pcm(file)))
                fmt = 'wav'
            options = {'protocol_whitelist': '', 'format_whitelist': fmt}
            sound = stack.enter_context(av.open(file, format=fmt, options=options))
            if not sound.streams.audio:
                raise ValueError(f'No audio stream in USM channel {channel}.')
            sounds.append(sound)
            # ADX demux duration may be estimated from padded block count.
            # The header stores the exact authored sample count.
            expected_audio.append(int.from_bytes(header[12:16], 'big') if fmt == 'adx' else None)

        target = output.add_stream('libx264', rate=rate)
        target.cctx.width, target.cctx.height = width, height
        target.cctx.pix_fmt = 'yuv420p' if width % 2 == height % 2 == 0 else 'yuv444p'
        target.cctx.time_base = Fraction(video.time_base)
        target.cctx.thread_count = 3
        target.cctx.options = {'crf': '18', 'preset': 'veryfast'}
        targets = [target]
        for channel, sound in zip((c for c, _ in files), sounds):
            track = sound.streams.audio[0]
            stream = output.add_stream('aac', rate=48000)
            stream.cctx.layout = 'mono' if track.cctx.channels == 1 else 'stereo'
            stream.cctx.bit_rate = 160000
            stream.metadata['handler_name'] = f'Audio {channel + 1}'
            targets.append(stream)

        counts = [0] * len(targets)
        generators = [_usm_video_frames(source, video, video_key if encrypted else None)]
        generators.extend(_usm_sound_frames(sound, i, expected_audio[i - 1])
                          for i, sound in enumerate(sounds, 1))
        for _, index, frame in merge(*generators, key=lambda row: row[0]):
            if index == 0:
                if counts[0] % 60 == 0 and shutil.disk_usage(CACHE).free < reserve_bytes:
                    raise OSError('Insufficient temporary disk space to convert the movie.')
                counts[0] += 1
            else:
                counts[index] += frame.samples
            for packet in targets[index].encode(frame):
                output.mux(packet)
        if not counts[0] or video.frames and counts[0] != video.frames:
            raise ValueError(f'Incomplete video. Decoded {counts[0]} of {video.frames or "unknown"} frames.')
        for index, sound in enumerate(sounds, 1):
            track = sound.streams.audio[0]
            expected = expected_audio[index - 1]
            if expected is None:
                expected = round(track.duration * track.time_base * track.cctx.sample_rate) if track.duration else 0
            if not counts[index] or counts[index] + 31 < expected:
                raise ValueError(f'Incomplete audio track. Decoded {counts[index]} of {expected or "unknown"} samples.')
        for stream in targets:
            for packet in stream.encode():
                output.mux(packet)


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
        if not _CONVERSION.acquire(timeout=600):
            raise ValueError('The cutscene conversion queue timed out. Please try again.')
        try:
            with Path(path).open('rb') as file:
                with av.open(file, options={'format_whitelist': _FORMATS, 'protocol_whitelist': ''}) as source:
                    with av.open(result, mode='w', format='mp4') as output:
                        if source.format.name == 'usm':
                            _transcode_usm(path, source, output, reserve_bytes)
                        else:
                            _transcode(source, output, reserve_bytes)
        except av.error.FFmpegError as exc:
            raise ValueError('The cutscene could not be decoded completely. Check the CRI key '
                             'and source integrity, or download the original USM.') from exc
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
    from cri_keys import installation
    with installation(inv):
        path = movie_source(inv, key)
        if path == media_slot(inv, key, ROOT / 'movies').with_suffix('.mp4'):
            validate_import(path)
            with path.open('rb') as file:
                yield file
        else:
            with convert_movie(path, reserve_bytes=reserve_bytes) as result:
                yield result
