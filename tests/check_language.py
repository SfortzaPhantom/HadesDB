"""Read-only locale audit: python tests/check_language.py [cache-root] [--index-only]."""
import argparse
import gc
import json
import re
import sys
import warnings
from collections import Counter
from datetime import datetime
from pathlib import Path

import UnityPy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from inventory import DEFAULT

UnityPy.config.FALLBACK_UNITY_VERSION = "2022.3.21f1"
warnings.filterwarnings("ignore", message="No valid Unity version found.*")
EN = re.compile(r"(?:^|[/@_.-])(?:en|eng|english)(?:$|[/_.-])", re.I)
LOCALE = re.compile(r"@([a-z]{2}(?:_[a-z]{2})?)(?:\$\w+)?\.ys$", re.I)
MARKERS = {
    "locale": re.compile(rb'(?i)(?:\ben[-_]us\b|\ben[-_]gb\b|@en\b|\benglish\b|"en"\s*:)'),
    "config": re.compile(rb"(?i)(?:HeroCfg|HeroSkillCfg|StoryCfg|LocalizationTable|LanguageCfg|I18NTranslate|WordTipsCfg)"),
    "labels": re.compile(rb"(?i)(?:Verthandi|New Pact|Mourning Butterfly|Dimglare|Archaic Oath|Tidal Song|Gray Ibis)"),
    "prose": re.compile(rb"(?i)\b(?:deals? (?:physical|fire|water|ice|light|shadow|thunder|wind) (?:dmg|damage)|ultimate skill|normal attack|skill damage|aether codes?)\b"),
}
# Literal prefilters for large binary level data. Keep at least one required
# ASCII substring per alternative in MARKERS. The regex verifies every match.
NEEDLES = {
    "locale": b'en- en_ @en english "en"'.split(),
    "config": b'herocfg heroskillcfg storycfg localizationtable languagecfg i18ntranslate wordtipscfg'.split(),
    "labels": b'verthandi pact butterfly dimglare archaic tidal ibis'.split(),
    "prose": b'deal ultimate normal skill aether'.split(),
}


def scan(raw):
    remaining = set(MARKERS)
    for data in (raw, raw.replace(b"\x00", b"")):
        lower = data.lower()
        for label in tuple(remaining):
            if any(needle in lower for needle in NEEDLES[label]) and MARKERS[label].search(data):
                remaining.remove(label)
                yield label
        if not remaining or b"\x00" not in raw:
            break


def manifests(folder, files):
    paths, markers, voices = {}, set(), set()
    builds = sorted(folder.glob("assethash_*.bytes"), reverse=True,
                    key=lambda f: tuple(map(int, f.stem.split("_")[1:3])))
    for i, f in enumerate(builds):
        data = json.loads(f.read_bytes())
        listing = {}
        for line in data["assetHashList"]:
            path, key, *_ = line.split("|")
            listing[path] = key
            paths.setdefault(key, path)
            if EN.search(path):
                markers.add(path)
        if i == 0:
            i18n = [p for p in listing if "i18n" in p.lower()]
            languages = Counter(m[1] for p in i18n if (m := LOCALE.search(p)))
            print(folder.name, data["appVersion"], data["buildCode"], len(listing),
                  "i18n paths", len(i18n), dict(languages),
                  "present", [p for p in i18n if listing[p] in files])
            print("targets", {p: listing[p] in files for p in ("config.ys", "scripts32", "scripts64",
                  "i18ninfo.ys", "i18ntranslate/filename2fileidconfig.ys", "widget/system/pool.ys",
                  "crilipsexdata/en.ys") if p in listing})
    for f in folder.glob("voice_package_list_*.bytes"):
        voices.update(info["name"] for info in json.loads(f.read_bytes())["infos"])
    print("manifests", len(builds), "voices", sorted(voices), "files .ys", len(files),
          "English paths", sorted(markers), "present",
          sorted({paths[k] for k in files if paths.get(k) in markers}))
    return paths


def inspect(folder, index_only=False, since=None):
    files = {f.stem: f for f in folder.glob("*.ys")}
    print("sample", datetime.now().astimezone().isoformat(timespec='seconds'))
    paths = manifests(folder, files)
    if not files:
        return 0
    counts, types, sources, hits, texts = Counter(), Counter(), Counter(), Counter(), Counter()
    for i, (key, f) in enumerate(files.items()):
        if since is not None:
            stamp = f.stat()
            if max(stamp.st_mtime, getattr(stamp, "st_birthtime", stamp.st_mtime)) < since.timestamp():
                counts["older"] += 1
                continue
        path = paths.get(key)
        if not path:
            counts["unmapped"] += 1
            continue
        if path.lower().endswith((".usm", ".acb", ".awb", ".acf")):
            counts["media_skipped"] += 1
            continue
        if index_only and path != "asseturl.ys" and "i18n" not in path.lower():
            continue
        try:
            data = f.read_bytes()
            offset = data.index(b"UnityFS\0", 0, 128)
            env = UnityPy.load(data[offset:])
            if not env.assets:
                raise ValueError("No serialized assets")
            counts["UnityFS"] += 1
            # env.container resolves every preload dependency, even those outside this bundle.
            # The serialized file's container already has all the exported names.
            for asset in env.assets:
                for name in asset.container:
                    if EN.search(name) or "i18n" in name.lower():
                        hits["path", name] += 1
            for obj in env.objects:
                kind = obj.type.name
                if kind not in ("TextAsset", "MonoBehaviour", "MonoScript"):
                    continue
                counts[kind] += 1
                raw = obj.get_raw_data()
                if kind == "TextAsset":
                    types["/".join(path.split("/")[:2])] += 1
                    name = obj.assets_file.container.path_dict.get(obj.path_id) or obj.peek_name()
                    texts[Path(name or "").suffix.lower()] += 1
                    if path == "asseturl.ys":
                        lip = re.findall(rb"Assets/ABResources/CriLipsExData/en/[ -~]*?\.bytes", raw, re.I)
                        ui = re.findall(rb"Assets/[ -~]*?@en\.[A-Za-z]+", raw, re.I)
                        print("AssetUrl references only: EN lip files", len(set(lip)), "@en paths", sorted(set(ui))[:10])
                    if path.lower().endswith("i18ninfo_combattle.ys"):
                        print(path, json.loads(obj.read().m_Script))
                for label in scan(raw):
                    hits[label, path] += 1
                    sources[kind, label] += 1
        except Exception as exc:
            counts["errors"] += 1
            print("ERROR", path, type(exc).__name__, str(exc)[:120])
        if i % 100 == 0:
            gc.collect()
        if i and i % 2000 == 0:
            print("processed", i, "/", len(files), dict(counts))
    print("counts", dict(counts))
    print("TextAsset extensions", texts.most_common(24))
    print("TextAsset locations", types.most_common(24))
    print("matching objects", dict(sources), "matching paths", len(hits), hits.most_common(24))
    print("new .ys since start", len({f.stem for f in folder.glob("*.ys")} - set(files)))
    return counts["errors"] + counts["unmapped"]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', nargs='?', type=Path, default=DEFAULT)
    parser.add_argument('--index-only', action='store_true', help="Scan manifests and locale index bundles only")
    parser.add_argument('--since', type=datetime.fromisoformat, help="Scan bundles created or updated since this ISO date")
    args = parser.parse_args()
    base = args.root
    folders = [f for f in (base / p for p in ("android", "ios", "pc")) if f.is_dir()]
    if not folders and any(base.glob("assethash_*.bytes")):
        folders = [base]
    if not folders:
        sys.exit("No cache manifests found")
    sys.exit(int(bool(sum(inspect(f, args.index_only, args.since) for f in folders))))
