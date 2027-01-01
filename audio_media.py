"""Local CRI wave directory, verified PCM previews and private media imports."""
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
import mmap
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore
import wave

import av

import cri_bank
import cri_keys
import hca_runtime
from cutscene_export import convert_movie, media_slot, movie_source, validate_import
from inventory import CACHE, ROOT


_AUDIO = ('wav', 'flac', 'ogg', 'mp3', 'm4a', 'aac', 'webm', 'adx', 'hca')
_VIDEO = ('mp4', 'webm', 'mkv', 'ivf', 'usm')
_FORMATS = 'wav,flac,ogg,mp3,mov,mp4,m4a,3gp,3g2,mj2,aac,matroska,webm,adx,hca,usm'
_MAX_AUDIO = 128 << 20
_CONVERSIONS = BoundedSemaphore(2)
_INCOMPLETE = 'The audio ended before the declared duration. Supply a readable recording.'


def hca_key():
    return cri_keys.key()


def hca_options(subkey=0):
    key = hca_key()
    return {'hca_lowkey': str(key & 0xffffffff), 'hca_highkey': str(key >> 32),
            'hca_subkey': str(subkey)}


@dataclass
class _Track:
    path: Path
    metadata: dict
    offset: int = 0
    length: int = 0
    stream: int = 0
    subkey: int = 0


def _logical(inv, key):
    name = inv.names.get(key, '')
    path = PurePosixPath(name)
    if (not re.fullmatch('[a-f0-9]{32}', key) or key not in inv.entries
            or path.suffix.lower() not in ('.acb', '.awb', '.usm')
            or inv.paths.get(name) != key):
        raise KeyError('Unknown media file.')
    if path.is_absolute() or '..' in path.parts or re.search(r'[\\:\x00]', name):
        raise ValueError('Unsafe media path.')
    return path


@contextmanager
def _mapped(path):
    with path.open('rb') as file:
        if os.fstat(file.fileno()).st_size < 16:
            raise ValueError('Incomplete CRI bank.')
        with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as data:
            yield data


def _match_awb(inv, logical, expected):
    if not expected:
        return ''
    key = inv.paths.get(str(logical.with_suffix('.awb')))
    if key and inv.entries.get(key, {}).get('format') == '41465332':
        with inv.asset_path(key).open('rb') as file:
            if file.read(len(expected)) == expected:
                return key
    return ''


def linked_awb(inv, key):
    """Only join the exact manifest sibling matching the ACB's external AFS2 header."""
    try:
        logical = _logical(inv, key)
        if logical.suffix.lower() == '.acb':
            with _mapped(inv.asset_path(key)) as data:
                expected = cri_bank.streaming_header(data, cri_bank.bank_header(data))
                return _match_awb(inv, logical, expected)
    except (OSError, KeyError, ValueError, TypeError, struct.error):
        pass
    return ''


def _wave_info(header, size):
    # Recognize the high-bit variants of HCA header tags.
    tags = bytes(c & 0x7f for c in header)
    if tags.startswith(b'HCA\0') and tags[8:12] == b'fmt\0' and len(header) >= 30:
        channels = header[12]
        rate = int.from_bytes(header[13:16], 'big')
        blocks, delay, padding = struct.unpack_from('>IHH', header, 16)
        samples = blocks * 1024 - delay - padding
        length = int.from_bytes(header[6:8], 'big')
        frame_size = int.from_bytes(header[28:30], 'big')
        if not (1 <= channels <= 16 and 0 < rate <= 384000 and samples > 0
                and 30 <= length <= size and length + blocks * frame_size <= size):
            return dict(codec='HCA', error='Incomplete HCA waveform.')
        fields = dict(codec='HCA', channels=channels, sampleRate=rate,
                      duration=round(samples / rate, 4))
        mark = tags.find(b'ciph', 24, length)
        cipher = int.from_bytes(header[mark + 4:mark + 6], 'big') if mark >= 0 else 0
        fields['cipher'] = cipher
        if cipher not in (0, 56):
            fields['error'] = f'Unsupported HCA cipher type {cipher}.'
        return fields
    if header.startswith(b'\x80\x00') and len(header) >= 20:
        rate, samples = struct.unpack_from('>II', header, 8)
        fields = dict(codec='ADX', channels=header[7], sampleRate=rate,
                      duration=round(samples / rate, 4) if rate else 0)
        if header[19] in (8, 9):
            fields['error'] = 'Protected ADX. Import a readable copy to listen.'
        return fields
    for magic, codec in ((b'RIFF', 'WAV'), (b'OggS', 'OGG'), (b'fLaC', 'FLAC')):
        if header.startswith(magic):
            return dict(codec=codec)
    return dict(codec='Unknown', error='Unsupported waveform format. Import a readable copy.')


def _read_bank(path, is_awb, external):
    tracks, fields = [], {}

    def add(data, source, span, external):
        subkey = int.from_bytes(data[span[0] + 14:span[0] + 16], 'little')
        for wave_id, offset, length in cri_bank.waves(data, span):
            if not external and wave_id in prefetch:
                continue
            cues = labels.get((external, wave_id), [])
            meta = _wave_info(data[offset:offset + min(length, 256)], length)
            meta.update(waveId=wave_id, size=length, name=cues[0] if cues else f'Wave {wave_id}',
                        sourceKind='AWB' if external or is_awb else 'ACB')
            if len(cues) > 1:
                meta['cues'] = cues
            tracks.append(_Track(source, meta, offset, length, subkey=subkey))

    with _mapped(path) as data:
        header = cri_bank.bank_header(data)
        labels, prefetch = cri_bank.cue_labels(data, header)
        embedded = header.get('AwbFile')
        if embedded and embedded[1]:
            add(data, path, embedded, False)
        expected = cri_bank.streaming_header(data, header)
    if expected:
        match = external(expected)
        if match:
            fields['awbKey'], source = match
            with _mapped(source) as data:
                add(data, source, (0, len(data)), True)
        else:
            fields['audioError'] = 'This bank needs a matching external AWB from the same build.'
    if not tracks:
        fields.setdefault('audioError', 'No waveforms in this bank.')
    return tracks, fields


def _bank(inv, key, logical):
    def external(expected):
        awb = _match_awb(inv, logical, expected)
        if awb:
            return awb, inv.asset_path(awb)

    return _read_bank(inv.asset_path(key), logical.suffix.lower() == '.awb', external)


def standalone_bank(path, companion=None):
    """Only join supplied banks when the ACB header matches the companion bytes."""
    def external(expected):
        if companion:
            with companion.open('rb') as file:
                if file.read(len(expected)) == expected:
                    return '', companion
            raise ValueError('The AWB header does not match this ACB.')

    with path.open('rb') as file:
        is_awb = file.read(4) == b'AFS2'
    tracks, fields = _read_bank(path, is_awb, external)
    if fields.get('audioError'):
        raise ValueError(fields['audioError'])
    return tracks


def installed_companion(path, filename, inv):
    """Resolve an uploaded ACB only after confirming its bytes against this installation."""
    if not inv or not filename or '/' in filename or '\\' in filename or not filename.lower().endswith('.acb'):
        return None
    size = path.stat().st_size
    matches = set()
    for logical, key in inv.paths.items():
        if PurePosixPath(logical).name != filename or not logical.lower().endswith('.acb'):
            continue
        source = inv.asset_path(key)
        if source.stat().st_size == size and _same_bytes(path, source):
            if awb := linked_awb(inv, key):
                matches.add(awb)
    return inv.asset_path(matches.pop()) if len(matches) == 1 else None


def _same_bytes(left, right):
    with left.open('rb') as a, right.open('rb') as b:
        while chunk := a.read(256 << 10):
            if chunk != b.read(len(chunk)):
                return False
        return not b.read(1)


def _open(file):
    position = file.tell()
    header = file.read(4)
    file.seek(position)
    options = {'format_whitelist': _FORMATS, 'protocol_whitelist': ''}
    if bytes(c & 0x7f for c in header) == b'HCA\0':
        # Metadata only. HCA PCM is decoded by vgmstream.
        options.update(hca_options())
        return av.open(file, format='hca', options=options)
    return av.open(file, options=options)


def _stream_fields(stream):
    duration = float(stream.duration * stream.time_base) if stream.duration else 0
    codec = stream.cctx.name
    return dict(codec='ADX' if codec == 'adpcm_adx' else codec.upper(),
                channels=stream.cctx.channels, sampleRate=stream.cctx.sample_rate,
                duration=round(duration, 4))


def _movie(inv, key):
    path = movie_source(inv, key)
    kind = path.suffix[1:].upper() if path.suffix != '.ys' else 'USM'
    tracks = []
    with path.open('rb') as file, _open(file) as movie:
        for i, stream in enumerate(movie.streams.audio):
            fields = _stream_fields(stream)
            name = stream.metadata.get('title') or f'Audio {i + 1}'
            if stream.language and stream.language != 'und':
                name += f' · {stream.language}'
            fields.update(name=name, sourceKind=kind)
            tracks.append(_Track(path, fields, stream=i))
    return tracks, dict(sourceKind=kind)


def _override_dirs(slot, logical):
    if not slot.parent.is_dir():
        return []
    return [directory for directory in (slot, slot.parent / logical.with_suffix(''))
            if directory.parent.is_dir() and directory.resolve() == directory]


def _override(directories, index):
    for directory in directories:
        if index != 0 and not directory.is_dir():
            continue
        for ext in _AUDIO:
            choices = [directory / f'{index}.{ext}']
            if index == 0:
                choices.append(directory.with_name(directory.name + '.' + ext))
            for path in choices:
                if path.is_file() and path.resolve() == path:
                    return path
    return None


def _tracks(inv, key):
    logical = _logical(inv, key)
    movie = logical.suffix.lower() == '.usm'
    try:
        tracks, fields = _movie(inv, key) if movie else _bank(inv, key, logical)
    except (OSError, TypeError, ValueError, struct.error, av.error.FFmpegError) as error:
        raise ValueError('Incomplete or unsupported audio container.') from error
    slot = media_slot(inv, key, ROOT / 'audio')
    directories = _override_dirs(slot, logical)
    for i, track in enumerate(tracks):
        meta = track.metadata
        meta.update(id=i)
        meta.setdefault('duration', 0)
        replacement = _override(directories, i)
        if replacement:
            try:
                with replacement.open('rb') as file, _open(file) as audio:
                    if not audio.streams.audio:
                        raise ValueError('No audio stream.')
                    meta.update(_stream_fields(audio.streams.audio[0]), size=replacement.stat().st_size,
                                sourceKind=replacement.suffix[1:].upper())
                meta.pop('error', None)
                tracks[i] = _Track(replacement, meta)
            except (OSError, ValueError, av.error.FFmpegError):
                meta['error'] = 'Unreadable replacement recording.'
    if not movie:
        fields['duration'] = round(sum(t.metadata['duration'] for t in tracks), 4)
    fields.update(audioTracks=len(tracks), tracks=[t.metadata for t in tracks])
    return tracks, fields


def info(inv, key):
    """Track IDs are zero-based in AFS2 order, with external waves after embedded ones."""
    try:
        return _tracks(inv, key)[1]
    except ValueError as exc:
        return dict(tracks=[], audioTracks=0, audioError=str(exc))


def _hca_pcm(file, header, size, subkey):
    fields = _wave_info(header, size)
    if fields.get('error'):
        raise ValueError(fields['error'])
    if fields['codec'] != 'HCA' or not 8000 <= fields['sampleRate'] <= 192000:
        raise ValueError('Unsupported HCA header or sample rate.')
    blocks, delay, padding = struct.unpack_from('>IHH', header, 16)
    samples = blocks * 1024 - delay - padding
    channels = min(fields['channels'], 2)
    if samples * channels * 2 + 44 > _MAX_AUDIO:
        raise ValueError('The decoded WAV exceeds 128 MiB.')
    try:
        data = hca_runtime.decode(file, hca_key(), subkey)
        with wave.open(BytesIO(data), 'rb') as wav:
            if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) != (
                    fields['sampleRate'], channels, 2, samples):
                raise ValueError('The decoded HCA does not match the waveform header.')
            if len(data) < samples * channels * 2 + 44 or len(wav.readframes(samples)) != samples * channels * 2:
                raise ValueError(_INCOMPLETE)
    except (wave.Error, EOFError, OSError) as exc:
        raise ValueError('Could not decode the HCA waveform completely.') from exc
    return data


def _pcm(file, stream=0, subkey=0):
    result = BytesIO()
    header = file.read(256)
    size = file.seek(0, 2)
    file.seek(0)
    if header.startswith(b'RIFF') and int.from_bytes(header[4:8], 'little') + 8 > size:
        raise ValueError('Incomplete WAV data.')
    if bytes(c & 0x7f for c in header[:4]) == b'HCA\0':
        if stream != 0:
            raise ValueError('Missing audio stream.')
        return _hca_pcm(file, header, size, subkey)
    trim_length = None
    if header.startswith(b'\x80\0'):
        fields = _wave_info(header, size)
        if fields.get('error'):
            raise ValueError(fields['error'])
        # ADX demux duration includes its footer as another 32-sample block.
        # The authored sample count in the header is authoritative.
        trim_length = int.from_bytes(header[12:16], 'big')
    with _open(file) as source, wave.open(result, 'wb') as output:
        if not 0 <= stream < len(source.streams.audio):
            raise ValueError('Missing audio stream.')
        track = source.streams.audio[stream]
        channels = 1 if track.cctx.channels == 1 else 2
        rate = track.cctx.sample_rate
        if not 1 <= track.cctx.channels <= 16 or not 8000 <= rate <= 192000:
            raise ValueError('Unsupported channel count or sample rate.')
        output.setparams((channels, 2, rate, 0, 'NONE', 'not compressed'))
        resampler = av.AudioResampler(format='s16', layout='mono' if channels == 1 else 'stereo', rate=rate)
        expected = (trim_length if trim_length is not None else
                    round(track.duration * track.time_base * rate) if track.duration else 0)
        samples = written = 0

        def append(frames):
            nonlocal written
            for frame in frames:
                count = frame.samples
                if trim_length is not None:
                    count = max(0, min(count, trim_length - written))
                written += frame.samples
                length = count * channels * 2
                if result.tell() + length > _MAX_AUDIO:
                    raise ValueError('The decoded WAV exceeds 128 MiB.')
                if length:
                    output.writeframesraw(memoryview(frame.planes[0])[:length])

        for frame in source.decode(track):
            if frame.is_corrupt:
                raise ValueError('Damaged audio frame.')
            if not frame.samples:
                if expected and written + 31 < expected:
                    raise ValueError(_INCOMPLETE)
                continue
            samples += frame.samples
            append(resampler.resample(frame))
            if trim_length is not None and written >= trim_length:
                break
        append(resampler.resample(None))
        # A final ADX or AAC block can extend beyond the declared endpoint.
        # A partial stream must never be published as a complete recording.
        tolerance = 0 if trim_length is not None else 2048
        if not samples or written + tolerance < expected:
            raise ValueError(_INCOMPLETE)
    return result.getvalue()


def usm_pcm(path, stream):
    """Extract the same authored audio for a loose USM and an indexed cutscene."""
    from cutscene_export import _usm_audio_files, _usm_encrypted, _usm_keys
    CACHE.mkdir(exist_ok=True)
    _, audio_key = _usm_keys(hca_key())
    with _usm_audio_files(path, audio_key, _usm_encrypted(path)) as files:
        if not 0 <= stream < len(files):
            raise ValueError('Missing USM audio channel.')
        return _pcm(files[stream][1])


def _decode(track):
    error = track.metadata.get('error')
    if error:
        raise ValueError(error)
    if not _CONVERSIONS.acquire(timeout=600):
        raise ValueError('The audio conversion queue timed out. Try again shortly.')
    try:
        if track.metadata.get('sourceKind') == 'USM':
            return usm_pcm(track.path, track.stream)
        with track.path.open('rb') as file:
            if track.length:
                if track.length > _MAX_AUDIO:
                    raise ValueError('The waveform exceeds 128 MiB.')
                file.seek(track.offset)
                data = file.read(track.length)
                if len(data) != track.length:
                    raise ValueError(_INCOMPLETE)
                return _pcm(BytesIO(data), subkey=track.subkey)
            return _pcm(file, track.stream, track.subkey)
    except av.error.FFmpegError as exc:
        raise ValueError('Could not decode this recording completely. Import a readable copy.') from exc
    finally:
        _CONVERSIONS.release()


def _select(inv, key, track):
    tracks, fields = _tracks(inv, key)
    if type(track) is not int or not 0 <= track < len(tracks):
        raise KeyError(fields.get('audioError', 'Unknown audio track.'))
    return tracks[track]


def convert_audio(inv, key, track=0):
    """Return a complete PCM WAV from a selected waveform or movie track."""
    with cri_keys.installation(inv):
        return _decode(_select(inv, key, track))


def import_media(inv, key, track, extension, stream, size):
    """Validate a bounded local upload and atomically add an immutable override."""
    movie = track is None
    if extension not in (_VIDEO if movie else _AUDIO):
        raise ValueError('Unsupported media extension.')
    if not 0 < size <= ((1 << 30) if movie else _MAX_AUDIO):
        raise ValueError('Empty or oversized media upload.')
    logical = _logical(inv, key)
    if movie:
        if logical.suffix.lower() != '.usm':
            raise KeyError('Unknown cutscene.')
        target = media_slot(inv, key, ROOT / 'movies').with_suffix('.mp4')
    else:
        _select(inv, key, track)
        target = media_slot(inv, key, ROOT / 'audio') / f'{track}.wav'
    if target.exists():
        raise FileExistsError('A recording is already attached to this entry.')
    CACHE.mkdir(exist_ok=True)
    if shutil.disk_usage(CACHE).free < size + (256 << 20):
        raise OSError('Insufficient temporary disk space.')
    with NamedTemporaryFile(dir=CACHE, suffix='.' + extension, delete_on_close=False) as upload:
        remaining = size
        while remaining:
            part = stream.read(min(remaining, 1 << 20))
            if not part or len(part) > remaining:
                raise ValueError('Incomplete upload.')
            upload.write(part)
            remaining -= len(part)
        upload.close()
        source = Path(upload.name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, suffix='.part', delete_on_close=False) as stage:
            if movie:
                with convert_movie(source) as converted:
                    shutil.copyfileobj(converted, stage, length=1 << 20)
            else:
                with cri_keys.installation(inv):
                    stage.write(_decode(_Track(source, {})))
            length = stage.tell()
            stage.close()
            if movie:
                validate_import(Path(stage.name))
            if os.name == 'nt':
                os.rename(stage.name, target)  # On Windows rename fails for an existing file.
            else:
                os.link(stage.name, target)
    return dict(sourceKind='MP4' if movie else 'WAV', size=length)
