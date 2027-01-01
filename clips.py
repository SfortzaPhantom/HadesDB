"""Unity AnimationClip -> local-space Transform and morph tracks for the viewer.

The PC bundles store scalar curves in three consecutive banks. Bindings index
all banks together, including non-transform curves (e.g. Animator and face
weights). Transforms remain in Unity's coordinates and xyzw.
"""

from __future__ import annotations

from math import ceil, isfinite
from zlib import crc32

import numpy as np


_TRANSFORMS = {
    1: ("position", 3),
    2: ("quaternion", 4),
    3: ("scale", 3),
    4: ("quaternion", 3),  # Euler angles
}


def _info(clip):
    muscle = clip["m_MuscleClip"]
    duration = float(muscle["m_StopTime"] - muscle["m_StartTime"])
    fps = float(clip["m_SampleRate"])
    if not isfinite(duration) or duration < 0 or not 0 < fps <= 1000:
        raise ValueError("Invalid AnimationClip time range")
    return {"name": clip["m_Name"], "duration": duration, "fps": fps}


def info(obj) -> dict:
    """Read an AnimationClip ObjectReader. A single pose has duration 0."""
    return _info(obj.read_typetree())


def _path_index(paths):
    """Prefer exact paths; allow unambiguous suffixes below prefab wrappers."""
    exact, suffixes = {}, {}
    for path, node in paths.items():
        path = path.strip("/")
        exact[crc32(path.encode())] = node
        while "/" in path:
            path = path.split("/", 1)[1]
            key = crc32(path.encode())
            if suffixes.setdefault(key, node) != node:
                suffixes[key] = None
    suffixes.update(exact)
    return suffixes


def _sample_stream(stream, times, out):
    # Frame layout: float time, uint count, then {uint index, float a,b,c,d}.
    # Each cubic uses time since its own preceding key. Frames are sparse:
    # several components of one quaternion can have different knot times.
    words = np.asarray(stream["data"], dtype=np.uint32)
    floats = words.view(np.float32)
    n = out.shape[1]
    coefficients = np.zeros((4, n), dtype=np.float64)
    starts = np.zeros(n)
    offset = 0
    for frame, time in enumerate(times):
        while offset < len(words) and floats[offset] <= time + 1e-6:
            stamp = float(floats[offset])
            count = int(words[offset + 1])
            offset += 2
            records = words[offset:offset + 5 * count].reshape(count, 5)
            offset += 5 * count
            idx = records[:, 0]
            coefficients[:, idx] = records[:, 1:].view(np.float32).T
            # The first frame holds defaults at -FLT_MAX. Avoid evaluating
            # polynomials over that fictitious interval.
            starts[idx] = stamp if stamp > -1e30 else 0
        a, b, c, d = coefficients
        dt = time - starts
        out[frame] = ((a * dt + b) * dt + c) * dt + d


def _sample_curves(data, times):
    stream, dense = data["m_StreamedClip"], data["m_DenseClip"]
    constants = data["m_ConstantClip"]["data"]
    # Unity stores object-reference keys after the continuous streamed curves.
    # They occupy binding slots even though the viewer only emits transforms and morphs.
    s = stream["curveCount"] + stream.get("discreteCurveCount", 0)
    d = dense["m_CurveCount"]
    if (s + d + len(constants)) * len(times) > 16_000_000:
        raise ValueError("AnimationClip sample budget exceeded")
    values = np.empty((len(times), s + d + len(constants)), dtype=np.float64)
    if s:
        _sample_stream(stream, times, values[:, :s])
    if d:
        samples = np.asarray(dense["m_SampleArray"]).reshape(dense["m_FrameCount"], d)
        t = (times - dense["m_BeginTime"]) * dense["m_SampleRate"]
        t = t.clip(0, len(samples) - 1)
        floor = t.astype(np.int64)
        frac = (t - floor)[:, None]
        values[:, s:s+d] = samples[floor] * (1 - frac) + samples[np.ceil(t).astype(int)] * frac
    values[:, s+d:] = constants
    return values, s + d


def _euler_to_quaternion(angles):
    # Unity's default Z-X-Y order in degrees, q = qY * qX * qZ.
    half_angles = np.deg2rad(angles.T) * 0.5
    x, y, z = np.sin(half_angles)
    u, v, w = np.cos(half_angles)
    return np.column_stack((
        x*v*w + u*y*z, u*y*w - x*v*z, u*v*z - x*y*w, u*v*w + x*y*z,
    ))


def decode(obj, paths: dict[str, int], shapes: dict[int, list[str]] | None = None) -> dict:
    """Sample Unity's dense and streamed curves at the clip's authored rate."""
    return _decode(obj.read_typetree(), _path_index(paths), shapes)


def timeline_clip(obj):
    """Keep the original bindings and curve banks. A timeline may have no prefab rig."""
    clip = obj.read_typetree()
    muscle = clip['m_MuscleClip']
    bindings = clip['m_ClipBindingConstant']['genericBindings']
    hashes = {b['path'] & 0xFFFFFFFF for b in bindings if b['typeID'] == 4}
    result = dict(_info(clip), start=muscle['m_StartTime'], curves=muscle['m_Clip']['data'],
                  bindings=bindings, tracks=[])
    for binding in bindings:
        if script := binding.get('script'):
            script['m_PathID'] = str(script['m_PathID'])
    if hashes:
        tracks = _decode(clip, {key: key for key in hashes})['tracks']
        for track in tracks:
            track['pathHash'] = track.pop('node')
        result['tracks'] = tracks
    return result


def _decode(clip, indices, shapes=None):
    meta = _info(clip)
    muscle = clip["m_MuscleClip"]
    duration, fps = meta["duration"], meta["fps"]
    frames = max(1, ceil(duration * fps - 1e-4)) if duration else 0
    if frames > 100_000:
        raise ValueError("AnimationClip is too long")
    times = np.arange(frames + 1, dtype=np.float64) / fps
    times[-1] = duration
    curves, dynamic = _sample_curves(muscle["m_Clip"]["data"], times + muscle["m_StartTime"])
    stamps = times.tolist()
    # Unity's BlendShape binding uses the hash of the raw channel name. The
    # order of the channels can differ between a battle mesh and a UI mesh.
    morphs = {
        (node, crc32(name.encode())): f"morphTargetInfluences[{i}]"
        for node, names in (shapes or {}).items() for i, name in enumerate(names)
    }
    offset = 0
    tracks = []
    for binding in clip["m_ClipBindingConstant"]["genericBindings"]:
        attr = binding["attribute"]
        node = indices.get(binding["path"] & 0xFFFFFFFF)
        kind = binding["typeID"]
        if kind == 4:
            prop, width = _TRANSFORMS.get(attr, (None, 1))
        elif kind == 137 and binding.get("customType") == 20:
            prop, width = morphs.get((node, attr & 0xFFFFFFFF)), 1
        else:
            prop, width = None, 1
        start = offset
        offset += width
        if node is None or prop is None:
            continue
        values = curves[:1 if start >= dynamic else None, start:offset]
        if values.shape[1] != width or not np.isfinite(values).all():
            raise ValueError("Invalid curve in AnimationClip")
        if kind == 137:
            values = np.clip(values * .01, 0, 1)
        elif prop == "quaternion":
            if attr == 4:
                values = _euler_to_quaternion(values)
            length = np.linalg.norm(values, axis=1)
            if np.any(length < 1e-8):
                continue
            values = values / length[:, None]
            # Keep equivalent orientations on the same quaternion hemisphere.
            dots = np.sum(values[1:] * values[:-1], axis=1)
            values[1:] *= np.cumprod(np.where(dots < 0, -1, 1))[:, None]
        values = np.round(values, 7)
        if len(values) > 1 and np.all(values == values[0]):
            values = values[:1]
        tracks.append({
            "node": node, "property": prop,
            "times": stamps if len(values) > 1 else [0.0],
            "values": values.ravel().tolist(),
        })
    return {"duration": duration, "tracks": tracks}
