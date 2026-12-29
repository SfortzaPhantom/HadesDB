"""Metadata only for SofdecAsset USM containers in the local PC manifest."""
from pathlib import Path, PurePosixPath
import re
import struct


_CHUNK = struct.Struct('>4sIHHB2xB')
_IVF = struct.Struct('<4sHH4sHHIIII')
_LIMIT = 16 * 1024


def _read_headers(data, size):
    """Walk complete chunk headers, ignoring filenames and other source metadata."""
    if not data.startswith(b'CRID'):
        return {}
    channels = set()
    pos = 0
    while pos + _CHUNK.size <= len(data):
        kind, length, skip, padding, channel, entry_type = _CHUNK.unpack_from(data, pos)
        end = pos + 8 + length
        if skip < 24 or skip + padding > length or end > size:
            return {}
        if kind == b'@SFA' and entry_type == 1:
            channels.add(channel)
        if kind == b'@SFV' and entry_type == 0:
            start = pos + 8 + skip
            if start + _IVF.size > min(end - padding, len(data)):
                return {}
            magic, version, header_size, codec, width, height, rate, scale, frames, _ = _IVF.unpack_from(data, start)
            if (magic != b'DKIF' or version != 0 or header_size != 32
                    or codec != b'VP90' or not all((width, height, rate, scale, frames))):
                return {}
            return dict(width=width, height=height, fps=round(rate / scale, 4), frames=frames,
                        duration=round(frames * scale / rate, 4), audioTracks=len(channels), codec='VP9')
        pos = end
    return {}


def info(path):
    """Return displayable metadata for a physical USM file, or {} if unavailable."""
    try:
        with Path(path).open('rb') as stream:
            return _read_headers(stream.read(_LIMIT), stream.seek(0, 2))
    except OSError:
        return {}


def appearance(logical_path):
    """Candidate character or costume ID from the movie's manifest name.

    The leading digits in story IDs usually designate chapters. Handle only
    the separate character side-story namespace. Do not infer the form of a
    character from a name alone.
    """
    path = PurePosixPath(logical_path.lower())
    if path.suffix != '.usm':
        return ''
    folder = str(path.parent)
    if folder == 'sofdecasset/story':
        match = re.fullmatch(r'story_2(1\d{3})0112_\d+', path.stem)
        return match[1] if match else ''
    if folder not in {'sofdecasset/function/draw', 'sofdecasset/function/dlc',
                      'sofdecasset/function/pool', 'sofdecasset/activity'}:
        return ''
    match = re.search(r'(?:^|_)(1\d{3})(?:_skin(\d{2})|(\d{2}))?(?:_|$)', path.stem)
    return match[1] + (match[2] or match[3] or '') if match else ''
