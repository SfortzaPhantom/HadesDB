"""Decoded cache identity, atomic writes and concurrent preview requests."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import media_cache
import cri_keys
from tests.test_audio_media import _awb, _wav


class MediaCacheTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch('media_cache.CACHE', self.root / 'cache'))
        self.enterContext(patch('audio_media.ROOT', self.root))
        key = 'a' * 32
        self.key = key
        self.path = self.root / 'bank.ys'
        self.path.write_bytes(_awb([_wav(123)]))
        self.inv = SimpleNamespace(region='global', build=7, base=self.root,
                                   entries={key: {}}, names={key: 'bank.awb'},
                                   paths={'bank.awb': key}, asset_path=lambda _: self.path)

    def test_revision_and_source_invalidate_without_changing_original(self):
        original = self.path.read_bytes()
        first = media_cache.sound(self.inv, self.key, 0)
        self.assertEqual(first.read_bytes(), _wav(123))
        self.assertEqual(first, media_cache.sound(self.inv, self.key, 0))
        with patch.dict('os.environ', {'HADES_HCA_KEY': '0x1234'}):
            self.assertNotEqual(first, media_cache.sound(self.inv, self.key, 0))
        self.assertEqual(self.path.read_bytes(), original)
        self.path.write_bytes(_awb([_wav(456), _wav(789)]))
        second = media_cache.sound(self.inv, self.key, 0)
        self.assertNotEqual(first, second)
        self.assertEqual(second.read_bytes(), _wav(456))

    def test_single_writer_and_failed_output_not_published(self):
        target = self.root / 'cache' / ('a' * 64 + '.wav')
        calls = []

        def write(file):
            calls.append(1)
            file.write(b'complete')

        with ThreadPoolExecutor(max_workers=8) as pool:
            paths = list(pool.map(lambda _: media_cache._produce(target, 1, lambda: 1, write), range(16)))
        self.assertEqual(paths, [target] * 16)
        self.assertEqual(len(calls), 1)
        other = target.with_name('b' * 64 + '.wav')
        with self.assertRaisesRegex(ValueError, 'changed'):
            media_cache._produce(other, 1, lambda: 2, write)
        self.assertFalse(other.exists())
        self.assertFalse(list(self.root.rglob('*.part')))

    def test_installation_key_is_resolved_once_and_scoped(self):
        data = self.root / 'AetherGazer_Data'
        base = data / 'StreamingAssets/Windows'
        base.mkdir(parents=True)
        (data / 'cri_config.json').write_text(json.dumps({'hcaKey': '0x1234'}))
        self.inv.base = base
        self.inv.paths = {'movie.usm': self.key}
        self.inv.entries = {self.key: {'format': '43524944', 'stamp': [123]}}
        with patch.dict('os.environ', {}, clear=True), patch('cri_keys._matches',
                side_effect=lambda path, value: value == 0x1234) as matches:
            default = cri_keys.key()
            with cri_keys.installation(self.inv):
                self.assertEqual(cri_keys.key(), 0x1234)
            with cri_keys.installation(self.inv):
                self.assertEqual(cri_keys.key(), 0x1234)
            self.assertEqual(cri_keys.key(), default)
            self.assertEqual(matches.call_count, 1)
