"""Reproduce the build 334 spot check: python tests/check_catalog.py [cache]."""
import gc
import io
import json
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from availability import unavailable_reason
from catalog import catalog, files
from inventory import DEFAULT, Inventory
from models import Library


SAMPLES = {
    "hero": "1084 1001 1017 1077 1099",
    "extra": "6081 6147 6148",
    "npc": "10001 10053 10083 10145 10187",
    "monster": "2017 2099 3042 5013 6153",
    "chibi": "1084 6084 9021 9068 9502 snowman_red",
    "prop": "ch_101200ui_prop_jelly ch_102101_prop_menu ch_107503ui_prop_chahu ch_xuanwen_107900 l15a_stele",
    "weapon": "1084 1012 109402 105501 1047 1005",
    "fx": "38530cfd 782ddd36 0816977a 06f113c5 c281796a",
}


def check(lib, key):
    payload = lib.model(key)
    size, = struct.unpack_from("<I", payload)
    assert 0 < size < len(payload) - 4 and size % 4 == 0, "metadata length"
    meta = json.loads(payload[4:4+size])
    body = memoryview(payload)[4+size:]
    nodes, parts, mats = meta["nodes"], meta["parts"], meta["materials"]
    assert nodes and any(p["visible"] for p in parts), "no visible geometry"
    assert all(-1 <= n["parent"] < i for i, n in enumerate(nodes)), "node hierarchy"

    def array(span, kind="<f4"):
        off, num = span
        assert off % 4 == 0 and min(off, num) >= 0 and off+4*num <= len(body), "buffer range"
        result = np.frombuffer(body, kind, num, off)
        assert np.isfinite(result).all(), "non-finite attribute"
        return result

    for p in parts:
        attrs, n = p["attrs"], p["vertices"]
        assert 0 <= p["node"] < len(nodes) and n > 0, "mesh"
        assert all(0 <= i < len(mats) for i in p["materials"]), "material index"
        assert len(array(attrs["position"])) == n*3, "positions"
        indices = array(attrs["index"], "<u4")
        assert len(indices) == sum(p["groups"]) and len(indices) % 3 == 0 and indices.max() < n, "triangles"
        for field, width in (("normal", 3), ("uv", 2), ("skinWeight", 4)):
            if field in attrs:
                assert len(array(attrs[field])) == n*width, field
        if "bones" in p:
            assert all(0 <= i < len(nodes) for i in p["bones"]), "bone index"
            assert len(array(p["bind"])) == len(p["bones"])*16, "bind poses"
            assert array(attrs["skinIndex"], "<u4").max() < len(p["bones"]), "skin index"
        for shape in p["shapes"]:
            ids = array(shape["indices"], "<u4")
            assert (ids < n).all() and len(array(shape["deltas"])) == len(ids)*3, "morph"

    refs = {m["texture"] for m in mats if m["texture"]}
    for ref in sorted(refs):
        with Image.open(io.BytesIO(lib.texture(ref, 128))) as image:
            assert image.format == "PNG" and max(image.size) <= 128, "texture"
            image.load()
    options = meta["clips"]
    summary = (f'{len(parts)} parts, {sum(p["vertices"] for p in parts)} vertices, '
               f'{len(refs)} maps, {len(options)} clips')
    if options:
        clip = lib.animation(key, options[0]["id"], True)
        summary += f' ({options[0]["name"]}, {len(clip["tracks"])} tracks)'
        for track in clip["tracks"]:
            width = {"position": 3, "scale": 3, "quaternion": 4}.get(track["property"], 1)
            assert 0 <= track["node"] < len(nodes), "track node"
            times = track["times"]
            assert times and 0 <= times[0] <= times[-1] <= clip["duration"], "duration"
            assert np.all(np.diff(times) > 0), "keyframe order"
            assert len(times)*width == len(track["values"]) and np.isfinite(track["values"]).all(), "track"
    return summary, meta["warnings"]


def check_exclusions(lib):
    inv = lib.inv
    active = catalog(inv)["entries"]
    original = catalog(inv, include_unavailable=True)["entries"]
    visible = {v["key"] for group in active for v in group["variants"]}
    hidden = {v["key"] for group in original for v in group["variants"]} - visible
    browseable = {entry["key"] for entry in files(inv)}
    assert hidden <= browseable, "filtered bundle lost from the file browser"
    reasons = {}
    for key in sorted(hidden):
        reasons[key] = unavailable_reason(lib, key)
        assert reasons[key], f"{key} was filtered despite available meshes"
    print(f"Checked {len(hidden)} catalog exclusions")
    return ({(g["kind"], g["code"]): g["variants"][0] for g in active},
            {(g["kind"], g["code"]): reasons[g["variants"][0]["key"]] for g in original
             if all(v["key"] in hidden for v in g["variants"])})


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    inv = Inventory(sys.argv[1] if len(sys.argv) > 1 else DEFAULT)
    lib = Library(inv)
    groups, excluded = check_exclusions(lib)
    failed = warned = unavailable = count = 0
    for kind, codes in SAMPLES.items():
        for code in codes.split():
            count += 1
            try:
                if (kind, code) in excluded:
                    unavailable += 1
                    print("FILTERED", kind, code, excluded[kind, code], flush=True)
                    continue
                model = groups[kind, code]
                summary, warnings = check(lib, model["key"])
                warned += bool(warnings)
                print("WARN" if warnings else "OK", kind, code, summary, *warnings[:2], flush=True)
            except Exception as exc:
                failed += 1
                print("FAIL", kind, code, type(exc).__name__, exc, flush=True)
            finally:
                lib.open.clear()
                lib.rigs.clear()
                lib.texture.cache_clear()
                gc.collect()
    print(f"Build {inv.build}: {count} models, {failed} failed, {unavailable} filtered, {warned} with warnings")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
