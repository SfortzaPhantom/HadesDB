"""Event collection, quest and minigame joins from small, independent fixtures."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import events


class EventFormatTests(unittest.TestCase):
    def test_literal_list_pair_and_wide_field_name(self):
        # A stripped prototype with literal row, ordered list and [item, amount].
        # The keys are read from the TSETS and KSTR/TSETV operands respectively.
        constants = [b'\x01\x00\x01\x07id\x03\x05',
                     b'\x01\x03\x00\x00\x03\x09\x03\x02', b'\x0fstage_list',
                     b'\x01\x03\x00\x00\x03\x0a\x03\x07', b'\x0breward']
        code = bytes((0x35, 1, 0, 0, 0x35, 2, 1, 0, 0x3d, 2, 2, 1,
                      0x34, 2, 0, 0, 0x35, 3, 3, 0, 0x3e, 3, 1, 2,
                      0x27, 3, 4, 0, 0x3c, 2, 3, 1))
        proto = bytes((0, 0, 4, 0, len(constants), 0, len(code)//4)) + code + b''.join(reversed(constants))
        raw = b'\x1bLJ\x02\x02' + bytes([len(proto)]) + proto + b'\x00'
        row, = events._literal_arrays(raw)
        self.assertEqual(row['stage_list'], [9, 2])
        self.assertEqual(row['reward'], [{0: None, 1: 10, 2: 7}])
        with self.assertRaises(ValueError):
            list(events._literal_arrays(raw[:-6]))

    def test_incomplete_installation(self):
        self.assertEqual(events.build(SimpleNamespace(paths={})), [])
        self.assertEqual(events.picture_keys([]), set())
        inv = SimpleNamespace(paths={'scripts32': 'key'}, asset_path=lambda key: key)
        with patch('events._script_files', side_effect=ValueError('bad data')), self.assertWarns(RuntimeWarning):
            self.assertEqual(events.build(inv), [])


class EventTests(unittest.TestCase):
    def setUp(self):
        self.files = {}
        self.inv = SimpleNamespace(paths={'scripts64': 's'}, entries={}, asset_path=lambda key: key,
                                   _story_data=({'11': 'Map/11'}, set(), {}), _story_archive={})
        self.enterContext(patch('events._script_files', return_value=self.files))
        self.enterContext(patch('events._literal_arrays', side_effect=lambda rows: iter(rows)))
        self.enterContext(patch('events._bytes', side_effect=lambda r: r))
        self.enterContext(patch('gallery._bytes', side_effect=lambda r: r))
        self.enterContext(patch('gallery.lua_constants', side_effect=lambda rows: iter(rows)))
        self.enterContext(patch('events.load_text', return_value={'a'*32: 'First <b>event</b>'}))

    def table(self, name, *rows):
        self.files['config/'+name+'.lua.bytes'] = rows

    def art(self, path, key, complete=True):
        self.inv.paths[path] = key
        self.inv.entries[key] = dict(complete=complete, counts={'28': 1})

    def test_split_chapter_owns_only_its_scenes_and_stages(self):
        self.table('activitycfg', dict(id=11, name='a'*32, activity_theme=7),
                   dict(id=12, name='Second event', activity_theme=7))
        self.table('chapterclientcfg', dict(id=5050014, name='Shared', chapter_list=[1, 2]))
        self.table('chaptercfg', dict(id=1, activity_id=11, section_id_list=[11, 999]),
                   dict(id=2, activity_id=12, section_id_list=[12]))
        self.table('battleactivitystorystagecfg', dict(id=11, name='Stage A'), dict(id=12, name='Stage B'))
        self.table('collectstorycfg', dict(id=11, activity=11, chapter_client_id=5050014, order=6),
                   dict(id=15, activity=11, chapter_client_id=5050014, order=1),
                   dict(id=12, activity=12, chapter_client_id=5050014, order=1))
        self.table('storycfg', dict(id=11, name='Scene A', videoPath='movie.usm'),
                   dict(id=12, name='Scene B', videoPath='wrong.usm'), dict(id=15, name='Intro'))
        self.inv.paths.update({'movie.usm': 'movie', 'wrong.usm': 'image'})
        self.inv.entries.update(movie=dict(format='43524944'), image=dict(format='40555446'))
        rows = {r['id']: r for r in events.build(self.inv)}
        first, second = rows['11'], rows['12']
        self.assertEqual((first['title'], second['title']), ('First event', 'Second event'))
        self.assertEqual(first['chapters'], ['Event 5050014'])
        self.assertEqual([x['id'] for x in first['scenes']], ['15', '11'])
        self.assertEqual(first['scenes'][1]['video'], 'movie')
        self.assertIsNone(second['scenes'][0]['video'])
        self.assertEqual([x['title'] for x in second['stages']], ['Stage B'])
        self.assertEqual([x['map'] for x in first['stages']], ['Map/11'])

    def test_nested_quest_groups_and_rewards(self):
        self.table('activitycfg', dict(id=1, activity_theme=8, name='Main', sub_activity_list=[2, 404],
                                       reward_show=[42], reward_show_permanent=[42, 777]),
                   dict(id=2, name='Quests', activity_template=4, sub_activity_list=[3]),
                   dict(id=3, name='Timed', activity_template=4))
        self.table('assignmentcfg12', dict(id=5, activity_id=3, name='Quest', desc='Win twice',
                                            reward=[{1: 42, 2: 100}, {1: 999, 2: 7}, {}]),
                   dict(id=6, activity_id=999, desc='Unrelated'), dict(id=7, activity_id=3))
        self.table('itemcfg4', dict(id=42, name='Token', icon='0042'))
        self.art('textureconfig/item_l/0042.ys', 'unfinished', False)
        self.art('textureconfig/item_s/0042.ys', 'icon')
        row, = events.build(self.inv)
        self.assertEqual(row['kind'], 'Activity')
        self.assertEqual(row['children'], [dict(id='2', title='Quests')])
        self.assertEqual(row['rewards'], [dict(id='42', title='Token', cover='icon', permanent=True, regular=True)])
        task, = row['missions']
        self.assertEqual((task['activity'], task['detail']), ('3', 'Win twice'))
        self.assertEqual(task['rewards'], [dict(id='42', title='Token', amount=100)])
        self.assertEqual(events.picture_keys([row]), {'icon'})

    def test_minigame_is_not_a_same_numbered_campaign_stage(self):
        self.table('activitycfg', dict(id=1, name='Race', activity_theme=1))
        self.table('battlechapterstagecfg', dict(id=22, name='Campaign'))
        self.table('activityparkourcfg', dict(activity_id=1, stage_id=22))
        self.table('battleparkourstagecfg', dict(id=22, name='Run', map_name='Race_01'))
        self.table('activitytetrisgamestagecfg', dict(activity_id=1, stageID=23, name='Blocks',
                                                      pre_story=22, post_story=404))
        self.table('storycfg', dict(id=22, name='Opening'))
        self.art('texturebg/activity_summerrace/race_01.ys', 'race')
        row, = events.build(self.inv)
        self.assertEqual([s['title'] for s in row['stages']], ['Run', 'Blocks'])
        self.assertEqual([s['id'] for s in row['scenes']], ['22'])
        self.assertEqual(events.picture_keys([row]), {'race'})

    def test_chapter_reruns_survive_but_redundant_child_is_linked_once(self):
        self.table('activitycfg', dict(id=1, activity_theme=7, name='Main', sub_activity_list=[2]),
                   dict(id=2, activity_theme=7, name='Child'), dict(id=3, activity_theme=8, name='Rerun'))
        self.table('chapterclientcfg', dict(id=11113, name='Interlude'))
        self.table('activitychapterpagecfg', *(dict(id=i, chapter_client_id=11113) for i in (1, 2, 3)))
        self.table('collectpicturecfg', dict(id=10, chapter_id=11113, picture='S0013'))
        self.art('comsingle/textureconfig/illustratedhandbook/collect_s/s0013.ys', 'thumb')
        self.art('comsingle/textureconfig/background/s0013.ys', 'full')
        rows = {r['id']: r for r in events.build(self.inv)}
        self.assertEqual(set(rows), {'1', '3'})
        self.assertEqual(rows['1']['kind'], 'Main story')
        self.assertEqual(rows['1']['chapters'], ['Chapter 13: Interlude'])
        self.assertEqual(rows['1']['children'], [dict(id='2', title='Child')])
        self.assertEqual(events.picture_keys(rows.values()), {'full'})
