"""Use tiny independent install trees to exercise both regional layouts."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from game_names import _translations, game_names
from inventory import CLIENT_ASSETS, Inventory, discover_sources


def manifest(folder, filename, paths, build=1):
    folder.mkdir(parents=True, exist_ok=True)
    lines = [f'{logical}|{key}|4' for logical, key in paths.items()]
    data = dict(appVersion=1, buildCode=build, versionName=f'v1.{build}', assetHashList=lines)
    path = folder / filename
    path.write_text(json.dumps(data), encoding='utf-8-sig')
    return path


class RegionalInventoryTests(unittest.TestCase):
    def test_combat_text_without_mesh_is_not_a_model(self):
        from catalog import catalog
        path = 'hptips/absorbhptips@en.ys'
        key = 'a' * 32
        inv = SimpleNamespace(region='global', version='test', build=303, source='Global',
                              paths={path: key}, entries={key: dict(complete=True, counts={'23': 1, '33': 1})})
        with patch('catalog.game_names', return_value=dict(heroes={}, enemies={}, source='test')):
            self.assertEqual(catalog(inv)['entries'], [])
        self.assertIn(path, inv.paths)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cn = self.root / 'cache' / 'pc'
        self.global_root = self.root / 'launcher' / 'AetherGazer' / CLIENT_ASSETS
        self.enterContext(patch('inventory.CACHE', self.root / 'index'))
        self.enterContext(patch.dict(os.environ, {'AG_CACHE': ''}))
        self.enterContext(patch('inventory._candidate_roots',
                                return_value=[self.root / 'launcher', self.cn.parent]))

    def test_detect_client_and_flat_cache_without_merging(self):
        cn, en = 'a' * 32, 'b' * 32
        manifest(self.cn, 'assethash_1_1_cn.bytes', {'config.ys': cn})
        (self.cn / f'{cn}.ys').write_bytes(b'CN!!')
        manifest(self.global_root, 'AssetHash.bytes', {'dynamicsticker/1000_01@en.ys': en})
        self.assertEqual(discover_sources(), {'cn': self.cn})
        location = self.global_root / 'b/b' / f'{en}.ys'
        location.parent.mkdir(parents=True)
        location.write_bytes(b'EN!!')
        self.assertEqual(discover_sources(), {'cn': self.cn, 'global': self.global_root})
        default = Inventory()
        self.assertEqual(default.region, 'cn')
        self.assertEqual(set(default.entries), {cn})
        with patch.dict(os.environ, {'AG_CACHE': str(self.root / 'launcher')}):
            other = Inventory()
            self.assertEqual(other.region, 'global')
            self.assertEqual(Inventory(self.cn).region, 'cn')
        self.assertEqual(other.asset_path(en), location)
        self.assertEqual(other.asset_path(en).read_bytes(), b'EN!!')
        with self.assertRaises(KeyError):
            other.asset_path(cn)
        with self.assertRaises(KeyError):
            other.asset_path('../invalid')

    def test_mixed_manifests_and_partial_refresh(self):
        old, new, en = 'a' * 32, 'b' * 32, 'c' * 32
        manifest(self.cn, 'assethash_1_1_a.bytes', {'scripts64': old})
        manifest(self.cn, 'assethash_1_2_b.bytes', {'scripts64': new}, 2)
        global_manifest = manifest(self.cn, 'assethash_en_1_3_c.bytes', {'scripts64': en}, 3)
        for key in (old, en):
            (self.cn / f'{key}.ys').write_bytes(b'data')
        path = self.cn / f'{new}.ys'
        path.write_bytes(b'xx')
        self.assertEqual(Inventory(self.cn).paths, {'scripts64': old})
        path.write_bytes(b'data')
        self.assertEqual(Inventory(self.cn).paths, {'scripts64': new})
        self.assertEqual(Inventory(self.cn, region='global').paths, {'scripts64': en})
        self.assertEqual(set(Inventory(global_manifest).entries), {en})

    def test_global_only_and_missing_or_invalid_files(self):
        key = 'a' * 32
        manifest(self.global_root, 'assethash_en_1_1_abc.bytes', {'config.ys': key})
        (self.global_root / ('b' * 32 + '.ys')).write_bytes(b'data')
        self.assertEqual(discover_sources(), {})
        (self.global_root / f'{key}.ys').write_bytes(b'data')
        (self.global_root / 'assethash_en_1_2_abc.bytes').write_bytes(b'{')
        with self.assertWarns(RuntimeWarning):
            self.assertEqual(Inventory().region, 'global')


class NameTests(unittest.TestCase):
    def test_translation_keys_are_scoped_and_ambiguous_names_skipped(self):
        source = {'a': ['薇儿丹蒂', '重名'], 'b': {'1': '重名', '2': '朝约'}}
        target = {'b': {'2': 'New Pact', '1': 'Second'}, 'a': ['Verthandi', 'First']}
        inv = SimpleNamespace(paths={'i18ntranslate/translate/zh_cn.ys': 'zh',
                                     'i18ntranslate/translate/en.ys': 'en'})

        def bundle(code):
            ref = SimpleNamespace(deref=lambda: SimpleNamespace(type=SimpleNamespace(name='TextAsset')),
                                  raw=json.dumps(source if code == 'zh' else target).encode('utf-8-sig'))
            return SimpleNamespace(container={'data': ref})

        with patch('models.Library.bundle', side_effect=bundle), \
             patch('story_index._bytes', side_effect=lambda ref: ref.raw):
            lookup = _translations(inv)
        self.assertEqual(lookup['薇儿丹蒂'], 'Verthandi')
        self.assertEqual(lookup['朝约'], 'New Pact')
        self.assertFalse(lookup.get('重名'))

    def test_selected_game_names_keep_modifier_form_and_match_exact_ids(self):
        paths = {f'comchar/assets/comchar/artresources/char/{role}/{code}.ys': code
                 for role, code in [('hero', '1084'), ('monster', '2017'), ('npc', '10001')]}
        tips = {'1084': ('薇儿丹蒂', 'Test name'), '2017': ('虫种', 'BGT <Visbit>'),
                '10001': ('诺维赫', 'Novich'), '1099': ('月读', 'Absent')}
        inv = SimpleNamespace(paths=paths, _story_data=({}, set(), tips))
        names = game_names(inv)
        self.assertEqual(names['heroes'], {'1084': 'Test name · New Pact'})
        self.assertEqual(names['originals']['heroes'], {'1084': '薇儿丹蒂'})
        self.assertEqual(names['enemies'], {'2017': 'BGT <Visbit>'})
        self.assertEqual(names['npcs'], {'10001': 'Novich'})
        self.assertFalse(game_names(SimpleNamespace(paths={}))['heroes'])

    def test_localized_labels_take_priority_over_partial_names(self):
        inv = SimpleNamespace(paths={'scripts32': 'test'}, entries={'test': {'stamp': [4, 1]}},
                              asset_path=lambda key: Path('test.ys'))
        labels = {'heroes': {'1084': '薇儿丹蒂 · 朝约'}, 'chapters': {'10109': '岁在龙蛇'},
                  'stickers': {'dynamicsticker/1095_02': '托特·比心'}}
        translations = {'薇儿丹蒂': 'Verthandi', '朝约': 'New Pact', '岁在龙蛇': 'Chapter title'}
        with patch('game_names._script_labels', return_value=labels), \
             patch('game_names._translations', return_value=translations):
            names = game_names(inv)
        self.assertEqual(names['heroes']['1084'], 'Verthandi · New Pact')
        self.assertEqual(names['chapters']['10109'], 'Chapter title')
        self.assertEqual(names['originals']['chapters']['10109'], '岁在龙蛇')
        self.assertEqual(names['stickers']['dynamicsticker/1095_02'], '托特·比心')
