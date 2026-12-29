"""Rebuild chat stickers from Unity sprite references and discrete key times."""
from io import BytesIO
import re
import struct
import warnings


def _timeline(words, keys, start, stop):
    """A Unity streamed key stores a sprite table index in its constant term."""
    if not 0 < stop - start <= 60 or len(words) > 7 * 256 + 2:
        raise ValueError('Invalid sticker timeline')
    stream = struct.pack(f'<{len(words)}I', *words)
    end = round((stop - start) * 1000)
    frames, times = [], []
    pos = 0
    while pos < len(stream):
        time, count = struct.unpack_from('<fI', stream, pos)
        pos += 8
        if not count:
            break
        if count != 1:
            raise ValueError('Expected one sprite per key')
        curve, value = struct.unpack_from('<I12xf', stream, pos)
        pos += 20
        if curve or not value.is_integer() or not 0 <= value < len(keys):
            raise ValueError('Invalid sticker reference')
        # The default value precedes the clip at -FLT_MAX. Round absolute
        # timestamps before differencing to avoid drift across 30 Hz clips.
        stamp = 0 if time <= start else round((time - start) * 1000)
        if stamp >= end:
            break
        key = keys[int(value)]
        if not key:
            raise KeyError('Missing sticker frame')
        if not frames or frames[-1] != key:
            times.append(stamp)
            frames.append(key)
    delays = [b - a for a, b in zip(times, times[1:] + [end])]
    if len(frames) < 2 or times[0] != 0 or min(delays) <= 0:
        raise ValueError('Invalid sticker key times')
    return frames, delays


def _metadata(lib, key):
    # Global variants may point to a shared controller in another bundle.
    # Follow the prefab's actual PPtrs for both layouts.
    bundle = lib.bundle(key)
    animator = next(o.read() for o in bundle.objects.values() if o.type.name == 'Animator')
    controller = lib.ref(animator.m_Controller)
    if not controller:
        raise KeyError('Missing sticker controller')
    clips = lib.obj(controller, 'AnimatorController').read().m_AnimationClips
    if len(clips) != 1 or not (ref := lib.ref(clips[0])):
        raise KeyError('Missing unique sticker animation')
    clip = lib.obj(ref, 'AnimationClip').read()
    binding = clip.m_ClipBindingConstant
    if len(binding.genericBindings) != 1 or not binding.genericBindings[0].isPPtrCurve:
        raise ValueError('Expected a sprite animation')
    keys = []
    for ptr in binding.pptrCurveMapping:
        ref = lib.ref(ptr)
        frame = ref.split('/')[0] if ref else None
        entry = lib.inv.entries.get(frame, {})
        counts = entry.get('counts', {})
        if not entry.get('complete') or counts.get('28') != 1 or counts.get('213') != 1:
            raise KeyError('Missing single-sprite bundle')
        keys.append(frame)
    muscle = clip.m_MuscleClip
    stream = muscle.m_Clip.data.m_StreamedClip.data
    frames, delays = _timeline(stream, keys, muscle.m_StartTime, muscle.m_StopTime)
    result = dict(animated=True, frames=len(frames), frameKeys=frames, delays=delays,
                  cover=frames[0], duration=sum(delays) / 1000, loop=bool(muscle.m_LoopTime))
    if match := re.match(r'^(1\d{3})_', clip.m_Name):
        result['hero'] = match[1]
    return result


def index(inv):
    """Only advertise playable animations. A refresh recreates the inventory."""
    from models import Library

    if hasattr(inv, '_stickers'):
        return inv._stickers
    lib = Library(inv)
    rows = {}
    for path, key in inv.paths.items():
        if not path.startswith('dynamicsticker/') or not inv.entries[key].get('complete'):
            continue
        try:
            rows[key] = _metadata(lib, key)
        except (KeyError, FileNotFoundError):
            continue  # Parts of this animation are still being downloaded.
        except (ValueError, StopIteration, IndexError, AttributeError, OSError, TypeError, struct.error) as exc:
            warnings.warn(f'Cannot read sticker {path}: {exc}', RuntimeWarning)
    inv._stickers = rows
    return rows


def webp(lib, key):
    """Encode the original transparent canvases, including their positioning."""
    from archive import single_texture

    row = index(lib.inv)[key]
    frames = []
    for frame in row['frameKeys']:
        # Sprite.image trims the transparent margins separately for each pose.
        # The single Texture2D in every frame retains the stable canvas.
        texture = single_texture(lib, frame).read()
        width, height = texture.m_Width, texture.m_Height
        if min(width, height) < 1 or width * height * row['frames'] > 16_000_000:
            raise ValueError('Invalid sticker dimensions')
        if frames and frames[0].size != (width, height):
            raise ValueError('Inconsistent sticker frame sizes')
        frames.append(texture.image)
    result = BytesIO()
    frames[0].save(result, format='WEBP', save_all=True, append_images=frames[1:],
                   duration=row['delays'], loop=0 if row['loop'] else 1, lossless=True, method=1)
    return result.getvalue()
