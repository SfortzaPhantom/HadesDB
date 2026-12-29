import collections
import io
from types import SimpleNamespace
import unittest

from PIL import Image

from catalog import catalog
from inventory import DEFAULT, Inventory
from models import Library
from related import icon_png, icons, related


class RelatedTest(unittest.TestCase):
    def test_namespace_and_character_id_boundaries(self):
        paths = {
            'comchar/char/1084ui_tpose.ys': 'main',
            'billiardgame/spell/buff/buff_1084.ys': 'buff',
            'comchar/weapon/108403ui_weapon.ys': 'skin',
            'comcharq/char/6084_tpose.ys': 'mini',
            'comcharq/chardorm/9084_tpose.ys': 'dorm',
            'combattle/timeline/6084_timeline.ys': 'other',
            'comchar/assets/comchar/artresources/char/npc/10840.ys': 'npc',
            'comeffect/assets/comeffect/artresources/cooperateuniqueskill/1148_1084_1039.ys': 'team',
            'comeffect/assets/comeffect/artresources/effect/materials/fx_21084.ys': 'other_fx',
            'combattle/flowscript/modify1084skillstate.ys': 'battle',
            'c_1084.acb': 'voice',
            'comcharq/char/6139_tpose.ys': 'monster',
        }
        entries = {k: dict(complete=True, counts={'28': 2}) for k in paths.values()}
        inv = SimpleNamespace(paths=paths, entries=entries)
        rows = related(inv, '1084')
        self.assertEqual({r['key']: r['group'] for r in rows},
                         dict(skin='weapon', mini='chibi', dorm='chibi', team='fx', battle='battle'))
        self.assertTrue(all(r['textures'] == 2 and r['meshes'] == 0 for r in rows))
        self.assertEqual(related(inv, '1139'), [])
        self.assertEqual(icons(Library(inv), '1139'), [])
        with self.assertRaises(ValueError):
            related(inv, '.*')


class CachedRelatedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not DEFAULT.exists():
            raise unittest.SkipTest("Requires a PC cache")
        cls.inv = Inventory()
        mandatory = ['atlas/1084.ys', 'atlas/1055.ys', 'combattle/timeline/1084_timeline.ys',
                     'combattle/timeline/1055_timeline.ys']
        if cls.inv.build != 334 or any(path not in cls.inv.paths for path in mandatory):
            raise unittest.SkipTest("Requires the PC build 334 skill atlases and timelines")
        cls.lib = Library(cls.inv)

    def test_action_and_sprite(self):
        items = icons(self.lib, '1084')
        self.assertEqual([x['clip'] for x in items[:6]],
                         ['attack1', 'skill1', 'skill2', 'skill3', 'skill_qte', 'avoid'])
        self.assertEqual(items[5]['name'], '1084305')
        self.assertAlmostEqual(items[5]['duration'], 1.3, places=5)
        ultimate = next(i for i in items if i['name'] == '1084209')
        self.assertEqual(ultimate['frames'],130)
        self.assertAlmostEqual(next(e['time'] for e in ultimate['events'] if e['kind']=='hit'),2.0,places=3)
        unmapped = next(i for i in items if i['name'] == '1084212')
        self.assertIsNone(unmapped['clip'])
        self.assertIsNone(unmapped['duration'])
        self.assertEqual(next(i for i in icons(self.lib, '1055') if i['name'] == '1055203')['clip'],
                         'attack5')  # The animation does not always have the expected skill name.

    def test_all_cached_skill_sprites(self):
        counts = collections.Counter()
        for g in catalog(self.inv)['entries']:
            if g['kind'] != 'hero':
                continue
            items = icons(self.lib, g['code'])
            expected = sum(self.inv.entries[key]['counts'].get('213', 0)
                           for path in (f"atlas/{g['code']}.ys", f"combattle/atlas/skill_{g['code']}.ys")
                           if (key := self.inv.paths.get(path)) and self.inv.entries[key].get('complete'))
            self.assertEqual(len(items), expected, g['code'])
            for row in items:
                counts[row['group']] += 1
                counts['linked'] += int(bool(row['clip']))
                with Image.open(io.BytesIO(icon_png(self.lib, row['id']))) as image:
                    self.assertEqual(image.format, 'PNG')
                    self.assertGreater(min(image.size), 0)
                    image.verify()
        self.assertGreaterEqual(counts['linked'], 6)
        self.assertGreaterEqual(counts['skills'], 9)
