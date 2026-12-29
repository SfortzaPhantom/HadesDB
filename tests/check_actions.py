"""Verify exact skill IDs, battle timeline links and the first matching base-model clip."""
from collections import Counter, defaultdict
import gc
import json
import math
from pathlib import Path
import struct
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from catalog import catalog
from inventory import DEFAULT, ROOT, Inventory
from models import Library
from related import icons


def validate(animation, node_count):
    duration = animation['duration']
    assert math.isfinite(duration) and duration >= 0
    changing = False
    for track in animation['tracks']:
        times = np.asarray(track['times'])
        width = {'position': 3, 'scale': 3, 'quaternion': 4}.get(track['property'], 1)
        values = np.asarray(track['values']).reshape(-1, width)
        assert 0 <= track['node'] < node_count
        assert len(times) == len(values) and times[0] >= 0 and times[-1] <= duration + 1e-5
        assert np.isfinite(values).all() and np.isfinite(times).all()
        assert (np.diff(times) > 0).all()
        if not changing and len(times) > 1:
            changing = bool((np.ptp(values, axis=0) > 1e-5).any())
    return duration, changing


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    start = time.monotonic()
    inv = Inventory(sys.argv[1] if len(sys.argv) > 1 else DEFAULT)
    heroes = {g['code']: g for g in catalog(inv)['entries'] if g['kind'] == 'hero'}
    profiles = json.loads((ROOT / 'data/profiles.json').read_text('utf-8-sig'))
    lib = Library(inv)
    counts = Counter()
    issues = defaultdict(list)
    for code, profile in profiles.items():
        skills = profile.get('skills', [])
        if not skills:
            continue
        counts['profiles'] += 1
        counts['skills'] += len(skills)
        try:
            rows = {r['name']: r for r in icons(lib, code) if r['group'] == 'skills'}
            key = heroes[code]['variants'][0]['key']
            payload = lib.model(key)
            meta = json.loads(payload[4:4+struct.unpack_from('<I', payload)[0]])
            del payload
        except Exception as exc:
            issues['errors'].append((code, str(exc)))
            continue
        for skill in skills:
            name = str(skill.get('id', ''))
            try:
                row = rows.get(name)
                if not row:
                    issues['no_icon'].append(name)
                    continue
                counts['icon'] += 1
                if row['duration'] is None:
                    issues['no_timeline'].append(name)
                    continue
                counts['timeline'] += 1
                assert math.isfinite(row['duration']) and row['duration'] >= 0
                assert all(math.isfinite(e['time']) for e in row.get('events', []))
                clip = row['clip']
                if not clip:
                    issues['no_clip'].append(name)
                    continue
                counts['clip_link'] += 1
                if clip.lower() in ('stand', 'ui_stand', 'idle'):
                    issues['idle_link'].append(name)
                option = next((o for o in meta['clips'] if o['name'].lower() == clip.lower()), None)
                if not option:
                    issues['no_match'].append((name, clip))
                    continue
                counts['matched'] += 1
                anim = lib.animation(key, option['id'], True)
                duration, changing = validate(anim, len(meta['nodes']))
                del anim
                counts['decoded'] += 1
                if changing:
                    counts['dynamic'] += 1
                else:
                    issues['static'].append((name, clip))
                # The timeline can sequence several clips. Its duration need
                # not equal the native duration of the first matching clip.
                delta = abs(row['duration'] - duration)
                counts['duration_equal_1ms'] += int(delta <= .001)
                counts['duration_within_1_frame_30fps'] += int(delta <= 1/30 + 1e-5)
                if delta > 1/30 + 1e-5:
                    issues['duration_delta'].append((name, clip, round(row['duration'], 3), round(duration, 3)))
            except Exception as exc:
                issues['errors'].append((name, type(exc).__name__, str(exc)))
        lib.open.clear()
        lib.rigs.clear()
        gc.collect()
        if counts['profiles'] % 20 == 0:
            print(f"{time.monotonic()-start:.1f}s", counts, flush=True)
    print(json.dumps(dict(build=inv.build, counts=counts, issues=issues,
                          seconds=round(time.monotonic()-start,1)), ensure_ascii=False))
    return int(bool(issues.get('errors')) or counts['skills'] == 0 or counts['dynamic'] != counts['skills'])


if __name__ == '__main__':
    sys.exit(main())
