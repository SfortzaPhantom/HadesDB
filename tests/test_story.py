"""Story archive joins, tested with synthetic manifests and local PC data if present."""
import struct
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from inventory import DEFAULT, Inventory, discover_sources
from story_index import (_archive, _chapter, _columns, _name_reference, _scene_cues,
                         _tables, battle_tips, lua_constants, story_catalog,
                         story_lines, story_links, tip_records)


def block(name, rows):
    label = name.encode('ascii')
    data = struct.pack('<II', len(rows), len(label)) + label
    for key, value in rows:
        data += struct.pack('<II', key, len(value)) + value
    return struct.pack('<I', len(data)) + data


def fields(**values):
    raw = b''
    for name, value in values.items():
        payload = value.encode()
        raw += bytes([int(name[1:]) * 8 + 2, len(payload)]) + payload
    return raw


class StoryFormatTest(unittest.TestCase):
    def test_only_literal_speaker_and_unambiguous_scene_references(self):
        labels = ['StoryNameCfg', 'name', 'leftNameTxt_']
        direct = bytes((54, 6, 0, 0, 58, 6, 76, 6, 57, 6, 1, 6))
        large = bytes((54, 9, 0, 0, 41, 10, 125, 2, 56, 9, 10, 9, 57, 9, 1, 9))
        self.assertEqual(_name_reference(direct, labels), '76')
        self.assertEqual(_name_reference(large, labels), '637')
        self.assertIsNone(_name_reference(direct[:-1], labels))
        self.assertIsNone(_name_reference(direct+large, labels))
        self.assertIsNone(_name_reference(direct, ['StoryNameCfg', 'code', 'leftNameTxt_']))
        cues = _scene_cues([
            ([11], ['bgs_', 'C07_1', 'story_6065', 'story_v_out_10', 'story_v_out_10.awb', '11'], '76'),
            ([12], ['bgs_', 'C07_1', 'B04', 'story_v_out_10', 'story_v_out_10.awb', '11'], None),
            ([12, 13], ['story_1084'], '76'),
        ], {11, 12, 13}, {'c07_1', 'b04'})
        self.assertEqual(cues, {'11': dict(name='76', background='c07_1', sprite='story_6065',
                                           voice='story_v_out_10')})

    def test_localized_speakers_and_missing_text_are_not_invented(self):
        data = dict(lines={'0007': [[100, 102]]}, speakers={'6': 'a'*32},
                    cues={'0007': {'100': dict(name='6', sprite='story_10841')}})
        words = {100: ('本文', '', '', 'Example'), 101: ('原文', '角色', '', ''), 102: ('', '', '', '')}
        inv = SimpleNamespace(paths={}, _story_archive=data, _story_words=words, _story_heroes={'1084'})
        with patch('story_index.load_text', side_effect=[{'a'*32: 'Speaker'}, {'a'*32: '角色'}]):
            lines = story_lines(inv, '0007')
        self.assertEqual(lines[0]['speaker'], 'Speaker')
        self.assertEqual(lines[0]['speakerZh'], '角色')
        self.assertEqual(lines[0]['en'], 'Example')
        self.assertNotIn('hero', lines[0])  # A five-digit NPC is not a modifier form.
        self.assertNotIn('en', lines[1])
        self.assertTrue(lines[2]['unavailable'])
        self.assertEqual(story_lines(inv, '7'), [])

    def test_interlude_has_its_own_book(self):
        self.assertEqual(_chapter(10301), 'Chapter 1')
        self.assertEqual(_chapter(10113), 'Chapter 13')
        self.assertEqual(_chapter(11113), 'Chapter 13: Interlude')
        self.assertEqual(_chapter(6010001), 'Event 6010001')

    def test_literal_tables_and_script_id_lookup(self):
        body = bytes([0, 0, 0, 0, 2, 0, 0, 1, 0, 1, 7]) + b'id' + bytes([3, 11, 8]) + b'abc'
        raw = b'\x1bLJ\x02\x0a' + bytes([len(body)]) + body + b'\0'
        self.assertEqual(list(lua_constants(raw)), [{'id': 11}, 'abc'])
        with self.assertRaises(ValueError):
            list(lua_constants(raw[:-3]))
        inv = SimpleNamespace(paths={}, entries={})
        self.assertEqual(story_catalog(inv), [])
        self.assertEqual(story_lines(inv, '../../other'), [])

    def test_skip_irrelevant_table_and_decode_requested_columns(self):
        body = struct.pack('<I', 2) + block('ignored', [(11, b'irrelevant')])
        body += block('Story', [(22, bytes([8, 193, 1, 18, 3]) + b'abc')])
        rows = list(_tables(body, {'Story'}))
        self.assertEqual(len(rows), 1)
        name, code, payload = rows[0]
        self.assertEqual((name, code), ('Story', '22'))
        self.assertEqual(dict(_columns(payload)), {1: 193, 2: b'abc'})
        with self.assertRaises(ValueError):
            list(_tables(body[:-1], {'Story'}))
        with self.assertRaises(ValueError):
            dict(_columns(b'\x08\x80'))
        with self.assertRaises(ValueError):
            dict(_columns(b'\x12\x03x'))

    def test_story_uses_scene_map_and_guides_use_modifier_id(self):
        inv = SimpleNamespace(paths={'comchar/assets/comchar/artresources/char/hero/1084.ys': 'a'})
        raw = (struct.pack('<I', 3)
               + block('SceneMap', [(1010910, fields(f2='Map/PlotNormal/Chapter9/1010910_Trigger')),
                                    (5020103, fields(f2='Map/Activity/Activity1/OsirisPlot/5020103_Trigger')),
                                    (5010601, fields(f2='Map/Activity/Activity2/Slayer/5010601_Trigger'))])
               + block('Story', [(5020103, b'')])
               + block('BattleTips', [(101091002, fields(f2='二', f3='Second')),
                                      (101091001, fields(f2='一', f3='<color=#112233>First</color>')),
                                      (502010301, fields(f2='事件', f3='Event')),
                                      (501060101, fields(f2='说明', f3='Counter')),
                                      (108400001, fields(f2='你好', f3='Hello')),
                                      (403108406, fields(f2='技能', f3='Skill')),
                                      (403108407, fields(f2='技能', f3='中文')),
                                      (403108408, fields(f2='技能', f3='403107020')),
                                      (403108409, fields(f2='技能')),
                                      (1084, fields(f2='角色', f3='Character'))]))
        with patch('story_index._config_data', return_value=raw) as read:
            data = {row['id']: row for row in tip_records(inv)}
            english = battle_tips(inv)
            self.assertEqual(read.call_count, 1)
        self.assertEqual([r['id'] for r in data.values() if r.get('scene') == '1010910'],
                         ['101091001', '101091002'])
        self.assertEqual(english['101091001'], 'First')
        self.assertEqual(data['101091002']['chapter'], 'Chapter 9')
        self.assertEqual(data['502010301']['chapter'], 'Activity 1')
        self.assertEqual(data['501060101']['series'], 'Battle Tips')
        self.assertEqual(data['1084']['series'], 'Character Name')
        self.assertEqual(data['108400001']['series'], 'Character Voice')
        self.assertEqual(data['403108406']['series'], 'Skill Guide')
        self.assertEqual(data['403108406']['hero'], '1084')
        for key in ('403108407', '403108408', '403108409'):
            self.assertNotIn(key, english)
            self.assertEqual(data[key]['zh'], '技能')

    def test_images_and_video_do_not_require_config(self):
        art = 'comsingle/textureconfig/background/'
        thumb = 'comsingle/textureconfig/illustratedhandbook/collect_s/'
        portrait = 'comsingle/textureconfig/story/character/story_'
        video = 'SofdecAsset/story/story_'
        paths = ['comchar/assets/comchar/artresources/char/hero/1084.ys', art + 'a01.ys',
                 art + 'st01.ys', thumb + 'st01.ys', art + 'st02.ys',
                 portrait + '108404.ys', portrait + '10841.ys', video + '1010910.usm',
                 video + '210840112_2.usm', 'comchar/char/1084ui_story.ys']
        inv = SimpleNamespace(paths={p: str(i) for i, p in enumerate(paths)},
                              names={'98': thumb + 'st02.ys'})
        rows = story_links(inv)
        self.assertEqual(rows[art + 'a01.ys']['group'], 'bg')
        self.assertEqual(rows[art + 'st01.ys']['preview'], thumb + 'st01.ys')
        self.assertEqual(rows[thumb + 'st01.ys']['full'], art + 'st01.ys')
        self.assertEqual(rows[art + 'st02.ys']['group'], 'cg')
        self.assertNotIn('preview', rows[art + 'st02.ys'])
        self.assertEqual(rows[portrait + '108404.ys']['hero'], '1084')
        self.assertNotIn('hero', rows[portrait + '10841.ys'])
        self.assertEqual(rows[video + '1010910.usm']['chapter'], 'Chapter 9')
        self.assertEqual(rows[video + '210840112_2.usm']['hero'], '1084')
        self.assertNotIn('comchar/char/1084ui_story.ys', rows)
        self.assertEqual(tip_records(inv), [])


class LocalStoryTest(unittest.TestCase):
    def test_global_213_english_chapters_records_and_voice(self):
        if not (root := discover_sources().get('global')):
            self.skipTest('No Global installation')
        inv = Inventory(root, region='global')
        if inv.paths.get('scripts64') != '0d116774ed87368f069bbd8a12fca51c' or not all(
                name in inv.paths for name in ['i18ntranslate/translate/en.ys', 'i18ntranslate/fileiddata.ys']):
            self.skipTest('Requires matching English Global 213 scripts and localization')
        index = _archive(inv)
        chapters = index['chapters']
        self.assertEqual(chapters['Chapter 1']['title'], 'Dreams of Times Past')
        self.assertEqual(chapters['Legacy chapter 1']['title'], 'AGI Mecha Crisis')
        self.assertEqual(chapters['Chapter 13']['title'], 'Crepuscular Cloudsong')
        self.assertEqual(chapters['Chapter 13: Interlude']['title'], 'Reminiscence in the Rain')
        self.assertEqual(index['stageOwners']['1011316'], 'Chapter 13: Interlude')
        self.assertEqual(chapters['Event 6010001']['title'], 'Red & Green')
        self.assertIn('1284', chapters['Character 1084']['forms'])
        self.assertTrue(any(x['title'] == 'Foodie Gathering' for x in chapters['Character 1084']['readings']))
        scene = next(r for r in index['scenes'] if r['id'] == '101091001')
        self.assertEqual((scene['scene'], scene['chapter'], scene['order']), ('1010910', 'Chapter 9', 10))
        video = index['assets']['SofdecAsset/story/story_1010910.usm']
        self.assertEqual((video['storyId'], video['order']), ('101091002', 11))
        lines = story_lines(inv, scene['id'])
        self.assertEqual(len(lines), 87)
        self.assertEqual(lines[0]['background'], 'c07_1')
        self.assertEqual(lines[3]['id'], '109101004')
        self.assertEqual(lines[3]['speaker'], 'Tsukuyomi')
        self.assertEqual(lines[3]['voice'], 'story_v_out_109101')
        self.assertEqual(lines[3]['hero'], '1099')
        self.assertIn('Orochi', lines[3]['en'])

    def test_story_word_ids_and_picture(self):
        if not DEFAULT.exists():
            self.skipTest('No local AG cache')
        inv = Inventory()
        if not story_catalog(inv):
            self.skipTest('No local indexed scripts64')
        scene = next(s for s in story_catalog(inv) if s['id'] == '101091001')
        self.assertEqual(scene['chapter'], 'Chapter 9')
        lines = story_lines(inv, scene['id'])
        self.assertEqual(len(lines), scene['count'])
        self.assertEqual(lines[0]['id'], '109101001')
        self.assertTrue(all(line['zh'] for line in lines))
        ids = [int(line['id']) for line in lines]
        self.assertEqual(ids, sorted(set(ids)))
        self.assertEqual(story_lines(inv, '99-invalid'), [])
        for path, refs in story_links(inv).items():
            if path == 'comsingle/textureconfig/background/s0901.ys':
                self.assertIn(scene['id'], refs['stories'])

    def test_pc_localization_and_scene_links(self):
        if not DEFAULT.exists():
            self.skipTest('No local AG cache')
        inv = Inventory()
        if inv.paths.get('config.ys') != '90b382f35514093427ba764ec978e34e':
            self.skipTest('Requires PC config 307/334')
        tips = tip_records(inv)
        self.assertEqual(len(tips), 12415)
        en = battle_tips(inv)
        self.assertEqual(len(en), 2025)
        self.assertEqual(en['1084'], 'Verthandi')
        self.assertEqual(en['403108406'], 'Rapid Stab')
        self.assertEqual(sum(bool(t['en']) for t in tips if t.get('scene') == '1010910'), 17)
        links = story_links(inv)
        for path, row in links.items():
            for field in ('full', 'preview'):
                if field in row:
                    self.assertIn(row[field], inv.paths, path)
        video = 'SofdecAsset/story/story_1010910.usm'
        if video in inv.paths:
            self.assertEqual(links[video]['scene'], '1010910')
            self.assertEqual(links[video]['chapter'], 'Chapter 9')


if __name__ == '__main__':
    unittest.main()
