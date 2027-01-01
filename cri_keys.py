"""Resolve CRI keys for the selected local Global installation, privately."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import re
from threading import Lock

import av

_DEFAULT = 0x15E887143BFF51C6  # Aether Gazer (multi), vgmstream hca_keys.h
_active = ContextVar('hades_cri_key', default=None)
_lock = Lock()
_NAMES = {'hcakey', 'usmkey', 'crikey', 'criencryptionkey', 'hcaencryptionkey', 'usmencryptionkey'}


def _number(value):
    if isinstance(value, bool):
        raise ValueError('Invalid CRI key.')
    value = str(value).strip()
    key = int(value, 16 if value.lower().startswith('0x') else 10)
    if not 0 < key < 1 << 64:
        raise ValueError('Invalid CRI key.')
    return key


def key():
    value = os.environ.get('HADES_HCA_KEY')
    if value is not None:
        try:
            return _number(value)
        except ValueError as exc:
            raise ValueError('HADES_HCA_KEY must be an unsigned nonzero 64-bit key.') from exc
    return _active.get() or _DEFAULT


def _config_keys(data):
    if isinstance(data, dict):
        for name, value in data.items():
            if re.sub(r'[^a-z]', '', name.lower()) in _NAMES and isinstance(value, (str, int)):
                try:
                    yield _number(value)
                except ValueError:
                    pass
            elif isinstance(value, (dict, list)):
                yield from _config_keys(value)
    elif isinstance(data, list):
        for item in data:
            yield from _config_keys(item)


def _game_data(base):
    for path in (base, *base.parents):
        if path.name == 'AetherGazer_Data' and path.is_dir():
            return path
        data = path / 'AetherGazer_Data'
        if data.is_dir():
            return data
    return None


def _matches(path, candidate):
    # USM has no reliable encryption flag. Test decrypted VP9 frames on the installed file.
    from cutscene_export import _decrypt_usm_video, _ivf_packet, _packet_with_data, _usm_encrypted, _usm_keys
    try:
        if not _usm_encrypted(path):
            return None
        video_key, _ = _usm_keys(candidate)
        with path.open('rb') as file, av.open(file, format='usm') as source:
            video = source.streams.video[0]
            if video.cctx.name != 'vp9':
                return None
            video.cctx.thread_count = 1
            frames = 0
            for n, packet in enumerate(source.demux(video)):
                if n >= 128:
                    break
                if not packet.size:
                    continue
                data = _decrypt_usm_video(bytes(packet), video_key)
                for frame in video.decode(_ivf_packet(_packet_with_data(packet, data))):
                    if frame.is_corrupt:
                        return False
                    frames += 1
                if frames >= 8 and packet.size >= 0x240:
                    return True
        return False
    except (OSError, ValueError, IndexError, av.error.FFmpegError):
        return False


def _resolve(inv):
    data = _game_data(Path(inv.base).resolve())
    if not data:
        return _DEFAULT
    candidates = []
    for folder in (data.parent, data, data / 'StreamingAssets', Path(inv.base)):
        for name in ('cri_keys.json', 'cri_config.json', 'criware.json', 'criatom_config.json'):
            path = folder / name
            try:
                if path.is_file() and path.stat().st_size <= 1 << 20:
                    candidates.extend(_config_keys(json.loads(path.read_text('utf-8-sig'))))
            except (OSError, ValueError, TypeError):
                continue
    candidates = list(dict.fromkeys([*candidates, _DEFAULT]))
    # Prefer a small installed USM so an extracted configuration key can be verified.
    samples = sorted((key for name, key in inv.paths.items() if name.lower().endswith('.usm')
                      and inv.entries.get(key, {}).get('format') == '43524944'),
                     key=lambda k: inv.entries[k].get('stamp', [1 << 60])[0])[:8]
    for sample in samples:
        path = inv.asset_path(sample)
        for candidate in candidates:
            result = _matches(path, candidate)
            if result:
                return candidate
            if result is None:
                break
    # Unverified configuration values must not override the known Global key.
    return _DEFAULT


@contextmanager
def installation(inv):
    """Use the selected installation for this request, without sharing keys across builds."""
    if inv is None or os.environ.get('HADES_HCA_KEY') is not None:
        yield
        return
    with _lock:
        value = getattr(inv, '_hades_cri_key', None)
        if value is None:
            value = _resolve(inv)
            inv._hades_cri_key = value
    token = _active.set(value)
    try:
        yield
    finally:
        _active.reset(token)
