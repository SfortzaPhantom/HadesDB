"""Only Global art declared in the manifest may be fetched. No network in tests."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import hashlib

import artwork
from game_text import aligned_dialogue
from story_index import _scene_cues


class GlobalImports(unittest.TestCase):
    def test_exact_global_images_and_offline(self):
        inv = SimpleNamespace(region='global', paths={}, art_paths={}, art_sizes={}, art_candidates={})
        for i, name in enumerate(('background/b02.ys', 'loading/00_2.ys', 'background/../media.ys',
                                  'character/1012.ys', 'background/zero.ys')):
            inv.art_candidates['comsingle/textureconfig/'+name] = (str(i)*32, 400 if i!=4 else 0)
        artwork.offer(inv)
        self.assertEqual(set(inv.art_sizes), {'0'*32, '1'*32})
        inv.region = 'cn'
        inv.art_sizes.clear()
        artwork.offer(inv)
        self.assertFalse(inv.art_sizes)

    def test_checked_bytes_and_cache(self):
        data = b'example'
        key = hashlib.md5(data, usedforsecurity=False).hexdigest()
        inv = SimpleNamespace(region='global', build=303, art_ready={}, art_sizes={key:len(data)})
        with TemporaryDirectory() as tmp, patch.object(artwork, 'CACHE', Path(tmp)), \
                patch.object(artwork, 'build_opener') as opener, patch.object(artwork, 'inspect') as inspect:
            inspect.return_value = dict(complete=True, counts={'28': 1})
            for payload in (b'garbage', data):
                res = BytesIO(payload)
                res.status, res.headers = 200, {}
                opener.return_value.open.return_value = res
                if payload == data:
                    self.assertEqual(artwork.ensure(inv, key).read_bytes(), data)
                    self.assertTrue(artwork.ensure(inv, key).is_file())
                else:
                    with self.assertRaises(ValueError):
                        artwork.ensure(inv, key)
                    self.assertFalse(list(Path(tmp).rglob('*.ys')))
            self.assertEqual(opener.call_count, 2)

    def test_missing_battle_caption_does_not_shift_the_translation(self):
        rows = list(enumerate('甲乙丙丁戊'))
        self.assertEqual(aligned_dialogue(rows, list('甲乙丁戊'), list('ABDE')), {0:'A',1:'B',3:'D',4:'E'})
        self.assertFalse(aligned_dialogue(rows, ['甲'], []))

    def test_expression_refers_to_one_actor_in_a_transition(self):
        refs = ['actors_', 'actorSpriteComps128404', 'actorSpriteComps104902']
        blocks = [([1], refs, None), ([2], refs + ['characterEffect104902', 'split_1'], '562')]
        self.assertEqual(_scene_cues(blocks, {1,2}, set()),
                         {'2': dict(name='562',sprite='story_104902',expression='split_1')})
