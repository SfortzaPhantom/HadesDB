"""Read the local CDN manifest and the directory + object table of UnityFS v8."""
import collections
import json
import os
import re
import struct
import sys
import tempfile
import warnings
from pathlib import Path

import lz4.block


ROOT = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
CACHE = ROOT / ".cache"
DEFAULT = Path(os.environ.get("AG_CACHE", r"D:\AlphaPersei_CDN_Cache"))
SCHEMA = 2
CLIENT_ASSETS = Path('AetherGazer_Data/StreamingAssets/Windows')
_CACHE_FILE = re.compile(r'([a-f0-9]{32})\.ys', re.I)


def unpack(data, length, flags):
    kind = flags & 63
    if kind == 0:
        return data
    if kind not in (2, 3) or length > 16 << 20:
        raise ValueError(f"Unknown block {kind} / {length}")
    return lz4.block.decompress(data, uncompressed_size=length)


def object_counts(raw):
    # SerializedFile v22, little endian, with embedded type trees.
    if raw[8:12] != b'\0\0\0\x16' or raw[16] != 0:
        raise ValueError("Unsupported serialized file")
    pos = raw.index(0, 48) + 5
    with_trees, count = struct.unpack_from("<?I", raw, pos)
    pos += 5
    types = []
    for _ in range(count):
        cls = struct.unpack_from("<i", raw, pos)[0]
        types.append(cls)
        pos += 23 + (16 if cls == 114 else 0)
        if with_trees:
            nodes, strings = struct.unpack_from("<II", raw, pos)
            pos += 8 + nodes * 32 + strings
            pos += 4 + 4 * struct.unpack_from("<I", raw, pos)[0]
    size = struct.unpack_from("<I", raw, pos)[0]
    pos = (pos + 7) & ~3
    table = memoryview(raw)[pos:pos+size*24]
    if len(table) != size * 24:
        raise ValueError("Short object table")
    counts = collections.Counter(types[i] for i, in struct.iter_unpack("<20xI", table))
    return {str(k): v for k, v in counts.items() if k in (21, 23, 28, 33, 43, 74, 95, 137, 213)}


def inspect(path):
    with path.open('rb') as stream:
        start = stream.read(128)
        skip = start.find(b'UnityFS\0')
        if skip < 0:
            return dict(format=start[:4].hex())
        head = start[skip:]
        version = struct.unpack_from(">I", head, 8)[0]
        pos = head.index(0, head.index(0, 12) + 1) + 1
        size, packed, length, flags = struct.unpack_from(">QIII", head, pos)
        if version != 8 or flags & 0x80 or packed > 8 << 20:
            raise ValueError("Unexpected UnityFS header")
        pos = (pos + 20 + 15) & ~15
        stream.seek(skip + pos)
        info = unpack(stream.read(packed), length, flags)
        count = struct.unpack_from(">I", info, 16)[0]
        cab = re.search(rb"CAB-[0-9a-f]{32}", info[20+count*10:])[0].decode()
        if flags & 0x200:
            stream.seek(skip + ((pos + packed + 15) & ~15))
        raw = bytearray()
        for i in range(count):
            unpacked, packed, compression = struct.unpack_from(">IIH", info, 20+i*10)
            if packed > 16 << 20 or len(raw) > 16 << 20:
                raise ValueError("Unexpected metadata size")
            raw.extend(unpack(stream.read(packed), unpacked, compression))
            if len(raw) >= 48 + struct.unpack_from(">I", raw, 20)[0]:
                break
        return dict(cab=cab, offset=skip, counts=object_counts(raw), complete=(path.stat().st_size >= size + skip))


def _asset_root(path):
    """Accept the game folder, launcher folder, StreamingAssets, or the cache itself."""
    root = Path(path).expanduser().resolve()
    if root.is_file() and root.suffix.lower() == '.bytes':
        return root.parent
    for subdir in ('pc', CLIENT_ASSETS, Path('AetherGazer') / CLIENT_ASSETS,
                   Path('AetherGazerLauncher/AetherGazer') / CLIENT_ASSETS,
                   'StreamingAssets/Windows', 'Windows'):
        folder = root / subdir
        if folder.is_dir() and next(_manifest_paths(folder), None):
            return folder
    return root


def _manifest_paths(root):
    for folder in (root, root / 'manifests'):
        if folder.is_dir():
            for path in folder.glob('assethash*.bytes', case_sensitive=False):
                if re.fullmatch(r'assethash(?:_.*)?\.bytes', path.name, re.I):
                    yield path


def _load_manifests(root):
    for path in _manifest_paths(root):
        try:
            data = json.loads(path.read_bytes())
            rows = data['assetHashList']
            if not isinstance(rows, list) or not rows or not all(isinstance(s, str) for s in rows):
                raise ValueError('Missing asset entries')
            # The stock Windows manifest is simply named AssetHash.bytes. Unlike
            # the CN build it lists localized @en bundles alongside other regions.
            global_build = path.name.lower().startswith('assethash_en_') or any(
                '@en.ys|' in row or row.startswith('i18ntranslate/translate/en.ys|') for row in rows)
            region = 'global' if global_build else 'cn'
            yield region, int(data['appVersion']), int(data['buildCode']), path.name, data
        except (OSError, ValueError, TypeError, KeyError) as exc:
            warnings.warn(f'Skipping unreadable manifest {path.name}: {exc}', RuntimeWarning)


def _candidate_roots():
    for variable in ('AG_CACHE', 'HADES_GLOBAL'):
        if os.environ.get(variable):
            yield Path(os.environ[variable])
    yield DEFAULT
    yield ROOT / 'Global'
    yield ROOT / 'Alpha Persei Global'
    yield Path.home() / 'AppData/LocalLow/yongshi/AetherGazer'
    drives = ['D:/', 'C:/']
    if os.name == 'nt':
        import ctypes
        # Restrict probing to fixed local drives; mapped network drives may be offline.
        drives.extend(drive for drive in os.listdrives() if drive[:2] not in ('C:', 'D:')
                      and ctypes.windll.kernel32.GetDriveTypeW(drive) == 3)
    for drive in drives:
        yield Path(drive) / 'AlphaPersei_CDN_Cache'
        for location in ('Games', 'Program Files', 'Program Files (x86)'):
            for name in ('AetherGazer', 'AetherGazerLauncher_en_prod', 'AetherGazerLauncher', 'AG'):
                yield Path(drive) / location / name


def _asset_dirs(root):
    """The CDN stores files flat. Windows installations use <hex>/<hex>/<hash>.ys."""
    yield root
    for path in root.glob('[0-9a-fA-F]/[0-9a-fA-F]'):
        if path.is_dir():
            yield path


def _assets(root):
    for folder in _asset_dirs(root):
        with os.scandir(folder) as files:
            for file in files:
                match = _CACHE_FILE.fullmatch(file.name)
                if match and file.is_file():
                    yield match[1].lower(), file


def discover_sources():
    """Find populated local game installs, never treating a manifest alone as a client."""
    found = {}
    seen = set()
    for candidate in _candidate_roots():
        if not candidate.is_dir():
            continue
        root = _asset_root(candidate)
        if root in seen or not next(_manifest_paths(root), None):
            continue
        seen.add(root)
        installed = {key for key, _ in _assets(root)}
        if installed:
            for region, _, _, _, data in _load_manifests(root):
                if region not in found and any(
                    row.partition('|')[2][:32].lower() in installed for row in data['assetHashList']
                ):
                    found[region] = root
        if len(found) == 2:
            break
    return found


class Inventory:
    def __init__(self, base=None, refresh=False, region=None):
        self.requested = base
        if base is None and not region:
            base = os.environ.get('AG_CACHE')
        if not base:
            locations = discover_sources()
            base = locations.get(region or 'cn', locations.get('global', DEFAULT))
        self.base = _asset_root(base)
        sources = sorted(_load_manifests(self.base), reverse=True, key=lambda row: row[1:4])
        if region is None and Path(base).is_file():
            region = next((r[0] for r in sources if r[3].lower() == Path(base).name.lower()), None)
        if region is None:
            region = 'cn' if any(r[0] == 'cn' for r in sources) else 'global'
        selected = [s for s in sources if s[0] == region]
        if not selected:
            raise FileNotFoundError(f'No compatible AssetHash.bytes or assethash_*.bytes in {self.base}')
        self.region = region
        self.source = 'Global' if region == 'global' else 'China'
        _, self.app_version, self.build, self.manifest, newest = selected[0]
        self.version = newest.get('versionName', str(self.build))
        self.names = {}
        self.paths = {}
        self.art_paths, self.art_sizes, self.art_ready, self.art_candidates = {}, {}, {}, {}
        sizes = {}
        for _, _, _, _, source in selected:
            for line in source['assetHashList']:
                parts = line.split('|')
                if len(parts) >= 2 and re.fullmatch('[a-fA-F0-9]{32}', parts[1]):
                    key = parts[1].lower()
                    self.names.setdefault(key, parts[0])
                    if len(parts) > 2 and parts[2].isdecimal():
                        sizes.setdefault(key, int(parts[2]))
                        if source is newest and parts[0].startswith(('comsingle/textureconfig/background/', 'comsingle/textureconfig/loading/')):
                            self.art_candidates.setdefault(parts[0], (key, int(parts[2])))
        self._scan(refresh, len(sources) != len(selected), sizes)

    def _add_voice(self):
        """Only the completed English voice pack belonging to this Global client."""
        self.voice_manifest = ''
        self._voice_keys = set()
        if (self.region != 'global' or self.base.name.lower() != 'windows'
                or self.base.parent.name.lower() != 'streamingassets'
                or not 0 <= self.build < 100000):
            return
        version = self.app_version * 100000 + self.build
        root = self.base.parent / 'Voice' / 'en'
        path = root / f'voice_hash_en_{version}.bytes'
        if not path.is_file() or path.resolve() != path:
            return
        try:
            manifest = json.loads(path.read_bytes())
            if (not isinstance(manifest, dict) or manifest.get('versionName') != 'en'
                    or manifest.get('version') != version
                    or not isinstance(manifest.get('assetHashList'), list)):
                return
            rows = {}
            reserved = set(self.names.values())
            for entry in manifest['assetHashList']:
                parts = entry.split('|') if isinstance(entry, str) else []
                if (len(parts) < 3 or not re.fullmatch(r'[\w.-]+\.(?:acb|awb)', parts[0], re.I)
                        or not re.fullmatch('[a-fA-F0-9]{32}', parts[1])
                        or not re.fullmatch('[0-9]{1,12}', parts[2])):
                    continue
                logical, key, size = 'Voice/en/' + parts[0], parts[1].lower(), int(parts[2])
                if logical in reserved or key in self.names or key in self.entries or key in rows:
                    continue
                rows[key] = (logical, size)
                reserved.add(logical)
            self.voice_manifest = path.name
            for key, file in _assets(root):
                if key not in rows or key in self.entries:
                    continue
                logical, size = rows[key]
                try:
                    source = Path(file.path)
                    stat = file.stat()
                    if stat.st_size != size or size < 4 or source.resolve() != source:
                        continue
                    with source.open('rb') as stream:
                        marker = stream.read(4)
                except OSError:
                    continue
                if marker != (b'@UTF' if logical.lower().endswith('.acb') else b'AFS2'):
                    continue
                self._voice_keys.add(key)
                self._files[key] = file.path
                self.names[key] = logical
                self.entries[key] = dict(format=marker.hex(), stamp=[size, stat.st_mtime_ns])
        except (OSError, ValueError, TypeError) as exc:
            warnings.warn(f'Skipping unreadable voice manifest {path.name}: {exc}', RuntimeWarning)

    def _scan(self, refresh, mixed, sizes):
        CACHE.mkdir(exist_ok=True)
        cache_file = CACHE / ('inventory-global.json' if self.region == 'global' else 'inventory.json')
        old = {}
        if cache_file.exists() and not refresh:
            try:
                meta = json.loads(cache_file.read_bytes())
                if meta['schema'] == SCHEMA and meta['root'] == str(self.base):
                    old = meta['entries']
            except (OSError, ValueError, KeyError):
                pass
        self.entries = {}
        self.cabs = {}
        self._files = {}
        for key, file in _assets(self.base):
            if key in self.entries or (mixed and key not in self.names):
                continue
            try:
                stat = file.stat()
            except FileNotFoundError:
                continue  # An update removed this entry while the directory was open.
            stamp = [stat.st_size, stat.st_mtime_ns]
            item = old.get(key, {})
            if item.get('stamp') != stamp:
                try:
                    item = inspect(Path(file.path))
                except Exception as exc:
                    item = dict(error=str(exc))
                item['stamp'] = stamp
            self._files[key] = file.path
            self.entries[key] = item
        self._add_voice()
        # Manifest order gives precedence to the newest locally installed revision,
        # independently of the filesystem's enumeration order.
        for key, path in self.names.items():
            item = self.entries.get(key)
            if item is None or item['stamp'][0] < sizes.get(key, 0):
                continue
            previous = self.paths.get(path)
            if previous is None or self.entries[previous].get('complete') is False:
                self.paths[path] = key
            if 'cab' in item:
                self.cabs.setdefault(item['cab'], key)
        for key in self.entries.keys() - self.names.keys():
            self.paths[f'unknown/{key}.ys'] = key
            if 'cab' in self.entries[key]:
                self.cabs.setdefault(self.entries[key]['cab'], key)
        if self.entries != old:
            output = tempfile.NamedTemporaryFile(dir=CACHE, delete=False, suffix='.tmp', mode='w',
                                                 encoding='utf-8')
            temp = Path(output.name)
            try:
                with output:
                    output.write(json.dumps(dict(schema=SCHEMA, root=str(self.base), entries=self.entries),
                                            separators=(',', ':')))
                temp.replace(cache_file)
            finally:
                temp.unlink(missing_ok=True)

    def asset_path(self, key):
        """Resolve only a key observed on disk, including USM, ACB and scripts."""
        return Path(self._files[key])

    def source_root(self, key):
        if key not in self._files:
            raise KeyError('Unknown source key')
        return self.base.parent if key in self._voice_keys else self.base

    def relative_source(self, key):
        return self.asset_path(key).relative_to(self.source_root(key))

    def file(self, key):
        if key not in self.entries or 'cab' not in self.entries[key]:
            raise KeyError("UnityFS missing from the local cache")
        return self.asset_path(key)


if __name__ == "__main__":
    inventory = Inventory()
    print(inventory.manifest, len(inventory.entries), len(inventory.cabs))
    print(collections.Counter(x.get('error', x.get('format', 'unity')) for x in inventory.entries.values()).most_common(10))
    for cls in ('137', '43', '23', '74', '28'):
        paths = [k for k, v in inventory.paths.items() if cls in inventory.entries[v].get('counts', {})]
        print(cls, len(paths), collections.Counter('/'.join(p.split('/')[:2]) for p in paths).most_common(16))
