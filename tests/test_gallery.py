"""Handbook and localization regression checks independent of a game installation."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import gallery
from game_text import load_text, resolve_text


def bundle(*trees):
    def reference(tree):
        obj = SimpleNamespace(type=SimpleNamespace(name='MonoBehaviour'), read_typetree=lambda: tree)
        return SimpleNamespace(deref=lambda: obj)
    return SimpleNamespace(container={str(i): reference(tree) for i, tree in enumerate(trees)})


class TextTests(unittest.TestCase):
    def test_exact_key_file_and_offset(self):
        inv = SimpleNamespace(paths={'i18ntranslate/fileiddata.ys': 'keys',
                                     'i18ntranslate/translate/en.ys': 'en',
                                     'i18ntranslate/translate/zh_cn.ys': 'zh'})
        lookup = [dict(hash1=0xBC1C32815E868244, hash2=0xE9020333C45C0121,
                       translateFileName='collect_word', translateIndex=1)]
        for n in (-1, 2):
            lookup.append(dict(hash1=0, hash2=n+2, translateFileName='collect_word', translateIndex=n))
        dataset = {'keys': bundle(dict(keyToTranslateFileIdData=lookup)),
                   'en': bundle(dict(fileName='story', translates=['wrong', 'wrong']),
                                dict(fileName='collect_word', translates=['another', 'Photon Rail'])),
                   'zh': bundle(dict(fileName='collect_word', translates=['另一个', '光轨']))}
        code = '4482865e81321cbc21015cc4330302e9'
        with patch('models.Library.bundle', side_effect=dataset.get):
            self.assertEqual(load_text(inv), {code: 'Photon Rail'})
            self.assertEqual(resolve_text(code.upper(), load_text(inv)), 'Photon Rail')
            self.assertEqual(load_text(inv, 'zh_cn'), {code: '光轨'})
        self.assertEqual(load_text(inv), {code: 'Photon Rail'})
        self.assertEqual(load_text(SimpleNamespace(paths={})), {})
        self.assertEqual(resolve_text(code, {}), '')
        self.assertEqual(resolve_text('Direct text', {}), 'Direct text')

    def test_conflicting_entries_are_not_guessed(self):
        inv = SimpleNamespace(paths={'i18ntranslate/fileiddata.ys': 'a', 'i18ntranslate/translate/en.ys': 'b'})
        keys = [dict(hash1=0, hash2=0, translateFileName='t', translateIndex=i) for i in range(2)]
        data = {'a': bundle(dict(keyToTranslateFileIdData=keys)),
                'b': bundle(dict(fileName='t', translates=['one', 'two']))}
        with patch('models.Library.bundle', side_effect=data.get):
            self.assertFalse(resolve_text('0'*32, load_text(inv)))


class HandbookTests(unittest.TestCase):
    def setUp(self):
        self.inv = SimpleNamespace(paths={'scripts64': 's'}, entries={}, asset_path=lambda k: 'script',
                                   _story_data=({}, {}, {'2017': ('虫种', 'BGT <Visbit>')}))
        self.files = {}
        self.enterContext(patch('gallery._script_files', return_value=self.files))
        self.enterContext(patch('gallery._bytes', side_effect=lambda r: r))
        self.enterContext(patch('gallery.lua_constants', side_effect=lambda rows: rows))

    def table(self, name, *rows):
        self.files['config/'+name+'.lua.bytes'] = rows

    def add(self, path, key, count=1, complete=True):
        self.inv.paths[path] = key
        self.inv.entries[key] = dict(complete=complete, counts={'28': count})

    def test_glossary_records_and_stages_have_distinct_ids(self):
        self.table('tipscfg', dict(id=71501, define='COLLECT_WORD_TYPE_1', desc='Worldview'))
        self.table('collectwordcfg', dict(id=1001, type=1, name='Project', desc='<b>Text</b>'))
        self.table('stagearchivecfg', dict(id=1001, unlock_by_stage_id=5060104, desc='Version A'))
        self.table('stagearchivescollectcfg', dict(archive_id=1001, name='Notes', desc='Version B'),
                   dict(archive_id=1002, archive_type=3, archive_parameter=104202201),
                   dict(archive_id=1003, archive_type=4, archive_parameter=10))
        self.table('stagearchivescollectmomotalkcfg',
                   dict(id=3, momotalk_plot_id=10, speaker_desc='Last'),
                   dict(id=2, momotalk_plot_id=10, speaker_desc='First'),
                   dict(id=1, momotalk_plot_id=11, speaker_desc='Unrelated'))
        word, record, story, chat = gallery.build(self.inv)['world']
        self.assertEqual(word['id'], record['id'])
        self.assertNotEqual(word['source'], record['source'])
        self.assertEqual((word['detail'], word['group']), ('Text', 'Worldview'))
        self.assertEqual(record['detail'], 'Version B')
        self.assertEqual(record['alternate']['detail'], 'Version A')
        self.assertEqual(record['stage'], '5060104')
        self.assertEqual(story['story'], '104202201')
        self.assertEqual([x['text'] for x in chat['chat']], ['First', 'Last'])

    def test_cue_sheet_and_album_cover_are_explicit(self):
        self.table('musicalbumrecordcfg', dict(id=1, albumName='Album', cover='icon_CD_6'))
        self.table('musicrecordcfg',
                   dict(id=1, album=1, musicName='Same', cuesheet='bgm_a', cueName='bgm_b'),
                   dict(id=2, album=1, musicName='Same', cuesheet='bgm_c', cueName='bgm_b'))
        self.add('textureconfig/illustratedhandbook/musiccd/icon_cd_6.ys', 'cover')
        self.inv.paths.update({'bgm_a.acb': 'sheet', 'bgm_b.acb': 'wrong'})
        self.inv.entries.update({'sheet': dict(format='40555446'), 'wrong': dict(format='40555446')})
        a, b = gallery.build(self.inv)['music']
        self.assertEqual((a['cover'], a['group'], a['bank'], a['cue']), ('cover', 'Album', 'sheet', 'bgm_b'))
        self.assertIsNone(b['bank'])

    def test_only_complete_single_textures_are_exported(self):
        self.add('texturebg/illustratedhandbook/icon_world.ys', 'world')
        self.add('texturebg/illustratedhandbook/icon_music.ys', 'bad', count=2)
        self.add('textureconfig/illustratedhandbook/boss/2017.ys', 'enemy')
        self.add('comsingle/textureconfig/illustratedhandbook/collect_s/s0013.ys', 'thumbnail')
        self.add('comsingle/textureconfig/background/s0013.ys', 'full', complete=False)
        self.table('collectpicturecfg', dict(id=1, type=1, picture='S0013'))
        self.table('monstercfg', dict(id=2017, skill2='Attack', skill_desc2='Effect'))
        self.table('collectmonstercfg', dict(id=2017, hide=1))
        data = gallery.build(self.inv)
        self.assertEqual(gallery.picture_keys(data), {'world', 'enemy', 'thumbnail'})
        self.assertIsNone(data['illustrations'][0]['full'])
        monster, = data['opponents']
        self.assertEqual(monster['title'], 'BGT <Visbit>')
        self.assertEqual(monster['skills'], [dict(title='Attack', detail='Effect')])
        self.assertTrue(monster['hidden'])

    def test_missing_scripts_keep_the_cover_links(self):
        self.inv.paths.clear()
        self.add('texturebg/illustratedhandbook/icon_world.ys', 'world')
        data = gallery.build(self.inv)
        self.assertEqual(data['world'], [])
        self.assertEqual(gallery.picture_keys(data), {'world'})
        self.assertEqual(gallery.picture_keys({}), set())
