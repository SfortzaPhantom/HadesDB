"""Verify the reference snapshot and its joins to the user's PC data."""
from collections import Counter
import json
from pathlib import PurePosixPath
import unittest

from inventory import DEFAULT, ROOT, Inventory
from story_index import _columns, _config_data, _tables, _varint


def records(name):
    return json.loads((ROOT / 'data' / f'{name}.json').read_text('utf-8-sig'))


class ReferenceTest(unittest.TestCase):
    def test_functor_profiles(self):
        rows = records('functors')
        profiles = records('profiles')
        self.assertEqual(len(rows), len({r['id'] for r in rows}))
        self.assertEqual(Counter(r['type'] for r in rows),
                         {'Signature': 84, 'General': 25, 'Unawakened': 6})
        self.assertCountEqual([r['hero'] for r in rows if r['hero']], profiles.keys())
        self.assertEqual(len({r['effectId'] for r in rows if r['effectId']}), 109)
        for row in rows:
            with self.subTest(id=row['id']):
                self.assertEqual(bool(row['hero']), row['type'] == 'Signature')
                self.assertEqual(bool(row['effectId']), row['type'] != 'Unawakened')
                self.assertEqual(row['rarity'], row['id'][1])
                self.assertEqual((row['atk'], row['keyAtk']),
                                 {'3': (30, 10), '4': (60, 15), '5': (100, 20)}[row['rarity']])
                if row['hero']:
                    self.assertEqual(profiles[row['hero']]['zone'], row['zone'])
        example = next(r for r in rows if r['hero'] == '1084')
        self.assertEqual((example['id'], example['effectId']), ('2540002', '108401'))

    def test_sigil_slots(self):
        rows = records('sigils')
        self.assertCountEqual([int(row['id']) for row in rows], range(1, 83))
        for row in rows:
            with self.subTest(id=row['id']):
                self.assertEqual(len(row['slots']), 6)
                for pair in row['slots']:
                    self.assertEqual(len(pair), 2)
                    self.assertTrue(all(stat.strip() for stat in pair))
        self.assertEqual(next(r for r in rows if r['id'] == '25')['name'], 'Ship of Theseus')

    def test_reference_art(self):
        for table, count in (('functors', 420), ('sigils', 226)):
            seen = set()
            for row in records(table):
                with self.subTest(table=table, id=row['id']):
                    self.assertTrue(row['name'].strip() and row['effect'].strip())
                    self.assertTrue(row['source'].startswith(f'https://mimir.cat/{table}/'))
                    self.assertEqual(row['path'], row['images'][0])
                    for path in row['images']:
                        self.assertNotIn(path, seen)
                        seen.add(path)
                        file = PurePosixPath(path)
                        self.assertEqual(file.stem.split('$')[0], row['id'])
                        self.assertEqual(file.suffix, '.ys')
            self.assertEqual(len(seen), count)


class LocalReferenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not DEFAULT.exists():
            raise unittest.SkipTest('Requires a local PC cache')
        cls.inv = Inventory()
        if cls.inv.build != 334:
            raise unittest.SkipTest('Requires the PC 307/334 snapshot')

    def test_local_effect_ids_and_owners(self):
        config = _config_data(self.inv)
        effects = {code: dict(_columns(raw)) for _, code, raw in _tables(config, {'weapon_effect'})}
        if not effects:
            self.skipTest('Missing weapon_effect data in local cache')
        for row in records('functors'):
            if not row['effectId']:
                continue
            with self.subTest(id=row['id']):
                fields = effects[row['effectId']]
                self.assertEqual(str(fields[1]), row['effectId'])
                packed = fields.get(4, b'')
                if packed:
                    owner, end = _varint(packed, 0)
                    self.assertEqual(end, len(packed))
                    self.assertEqual(str(owner), row['hero'])
                else:
                    self.assertFalse(row['hero'])

    def test_cached_textures(self):
        available = 0
        for table in ('functors', 'sigils'):
            for row in records(table):
                for path in row['images']:
                    key = self.inv.paths.get(path)
                    if key and self.inv.entries[key].get('complete'):
                        self.assertGreater(self.inv.entries[key]['counts'].get('28', 0), 0, path)
                        available += 1
        if not available:
            self.skipTest('No local reference art downloaded')


if __name__ == '__main__':
    unittest.main()
