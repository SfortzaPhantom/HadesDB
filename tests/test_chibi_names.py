"""Model-to-name links must survive skins, reused actors and incomplete packs."""
import unittest
from unittest.mock import patch

from chibi_names import collect


class ChibiTests(unittest.TestCase):
    def collect(self, tables):
        with patch('chibi_names._table', side_effect=lambda _, name: tables.get(name, [])):
            return collect({})

    def test_exact_owner_and_npc_model(self):
        names = self.collect({
            'backhomeheroskincfg': [dict(id=104402, hero_id=1044, model='904402_tpose')],
            'backhomenpccfg': [dict(id=9602, model='9506_tpose', npc_name='Attendant Intern')],
            'bloodcardgamenpccfg': [dict(id=101, model='9508_tpose', name='Board Game Shopkeeper')],
            'idolpvenpccfg': [dict(icon='9503', model='', name='Unknown Actor')],
        })
        self.assertEqual(names, {'904402': ('', '1044'), '9506': ('Attendant Intern', ''),
                                 '9508': ('Board Game Shopkeeper', '')})

    def test_ambiguity_is_preserved_until_translation(self):
        rows = [dict(model_path='QWWorld/NPC/QW_NPC_9509', name=label)
                for label in ('first', '', 'second', 'first')]
        rows.append(dict(model_path='QWWorld/NPC/QW_MONSTER_2937', name='Monster'))
        self.assertEqual(self.collect({'sandplaythingcfg': rows}), {'9509': (('first', 'second'), '')})
        self.assertEqual(collect({}), {})

    def test_conflicting_owners_are_not_guessed(self):
        rows = [dict(model='9001_tpose', hero_id=i) for i in [1001, 1002]]
        self.assertEqual(self.collect({'backhomeheroskincfg': rows}), {})
