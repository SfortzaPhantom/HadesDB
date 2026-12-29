"""Verify model-to-speaker relationships on tiny independent fixtures."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from game_names import _model_names
from chibi_names import collect


class ModelNames(unittest.TestCase):
    def setUp(self):
        self.local = dict(chibi={}, modelNames={}, nameNotes={}, skins={},
                          npcs={'10003': 'Admin'}, originals={'npcs': {'10003': '我'}})
        self.inv = SimpleNamespace(region='global', paths={
            'comchar/assets/comchar/artresources/char/hero/6046.ys': 'a',
            'comchar/assets/comchar/artresources/char/npc/10003.ys': 'b',
            'comchar/char/10124ui_story.ys': 'c',
        }, _story_archive={})

    def test_prefab_overrides_transition_and_battle_tip(self):
        keys = {'1': '1'*32, '2': '2'*32, '3': '3'*32, '4': '4'*32}
        self.inv._story_archive = dict(speakers=keys, cues={'scene': {
            '001': dict(sprite='story_6045', name='1'),
            '002': dict(sprite='story_6046', name='2'),
            '003': dict(name='3'), '004': dict(name='4')}})
        en = dict(zip(keys.values(), ('Mintha', 'Leuce', 'Izuru Masayoshi', 'Thoth')))
        actors = {'001': '6046', '002': '6045', '003': '10003', '004': '10124'}
        _model_names(self.inv, self.local, en, {}, actors, {keys['3']: '伊鹤正芳'})
        self.assertEqual(self.local['modelNames']['6046'], 'Mintha')
        self.assertEqual(self.local['modelNames']['10124'], 'Thoth')
        self.assertEqual(self.local['npcs']['10003'], 'Izuru Masayoshi')
        self.assertEqual(self.local['originals']['npcs']['10003'], '伊鹤正芳')

    def test_shared_prefab_and_changed_reference(self):
        self.inv.paths['comcharq/char/6001_tpose.ys'] = 'another-key'
        _model_names(self.inv, self.local, {}, {'9520': (('Tourist', 'Visitor'), '')}, {}, {})
        self.assertNotIn('6001', self.local['modelNames'])
        self.assertNotIn('9520', self.local['chibi'])
        self.assertIn('Visitor', self.local['modelNames']['9520'])
        self.assertIn('Shared', self.local['nameNotes']['9520'])

    def test_pinball_and_dorm_use_the_model(self):
        fixtures = dict(pinballplayercfg=[
            dict(id=30907, model='CharDorm/activity/kaligames/3919_tpose', hero_id=0, desc='Warbane'),
            dict(id=30908, model='Other/3919_tpose', hero_id=0, desc='Other enemy')],
            backhomecustomercfg=[dict(id=10001, model='9501_tpose')])
        with patch('chibi_names._table', side_effect=lambda f, table: fixtures.get(table, [])):
            labels = collect({})
        self.assertEqual(labels['3919'], ('Warbane', ''))
        self.assertEqual(labels['9501'], ('Dorm customer · 10001', ''))
        self.assertNotIn('10001', labels)
