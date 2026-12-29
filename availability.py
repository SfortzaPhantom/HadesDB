"""Audit prefab mesh dependencies without decoding geometry or textures.

Run `python availability.py [cache]` after a cache update. The output is a
snapshot of missing dependencies, not a promise that every mesh will render.
"""
import gc
import json
import sys
from collections import Counter

from catalog import catalog
from inventory import DEFAULT, ROOT, Inventory
from models import Library


OUTPUT = ROOT / "data/unavailable.json"


def unavailable_reason(lib, key):
    """Keep ambiguous cases, local Mesh fallbacks, and partially usable prefabs."""
    inv = lib.inv
    entry = inv.entries[key]
    if not entry["complete"]:
        return "Partial download"
    if entry["counts"].get("43"):
        # Library.model falls back to the first local Mesh.
        return None

    prefab = lib.bundle(key)
    missing = set()
    builtins = False
    for obj in prefab.objects.values():
        if obj.type.name not in ("SkinnedMeshRenderer", "MeshFilter"):
            continue
        ptr = obj.read().m_Mesh
        if not ptr.m_PathID:
            continue
        if not 0 < ptr.m_FileID <= len(prefab.externals):
            return None  # inconclusive reference, avoid hiding a model
        name = prefab.externals[ptr.m_FileID - 1].path.split("/")[-1]
        if name in inv.cabs:
            target = inv.entries[inv.cabs[name]]
            if target["complete"] and target["counts"].get("43"):
                return None
        if name.startswith("CAB-"):
            missing.add(name)
        elif name.lower() in ("unity default resources", "unity_builtin_extra"):
            builtins = True
        else:
            return None
    if missing:
        return "Missing mesh bundles: " + ", ".join(sorted(missing))
    return "Built-in Unity meshes Unity" if builtins else "No mesh references"


def audit(inv, groups):
    lib = Library(inv)
    absent = {}
    checked, excluded, hidden = Counter(), Counter(), Counter()
    for group in groups:
        kind = group["kind"]
        for variant in group["variants"]:
            key = variant["key"]
            checked[kind] += 1
            reason = unavailable_reason(lib, key)
            if reason:
                absent[key] = reason
                excluded[kind] += 1
            if len(lib.open) >= 24:
                lib.open.clear()
                gc.collect()
        if all(v["key"] in absent for v in group["variants"]):
            hidden[kind] += 1
    for kind in sorted(checked):
        print(f"{kind}: {excluded[kind]} / {checked[kind]} variants unavailable, "
              f"{hidden[kind]} groups hidden")
    print(f"Build {inv.build}: {len(absent)} / {checked.total()} variants unavailable, "
          f"{hidden.total()} / {len(groups)} groups hidden")
    return absent


def main():
    inv = Inventory(sys.argv[1] if len(sys.argv) > 1 else DEFAULT)
    groups = catalog(inv, include_unavailable=True)["entries"]
    absent = audit(inv, groups)
    OUTPUT.parent.mkdir(exist_ok=True)
    tmp = OUTPUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(absent, ensure_ascii=False, sort_keys=True, indent=2) + "\n", "utf-8")
    tmp.replace(OUTPUT)


if __name__ == "__main__":
    main()
