from io import BytesIO
import struct
import unittest

from PIL import Image, ImageSequence

from inventory import DEFAULT, Inventory
from models import Library
import stickers


def _stream(*changes):
    data = b''.join(struct.pack('<fII12xf', time, 1, 0, index) for time, index in changes)
    data += struct.pack('<fI', float('inf'), 0)
    return struct.unpack(f'<{len(data) // 4}I', data)


class StickerTests(unittest.TestCase):
    def test_authored_times_and_pointer_order(self):
        words = _stream((-3e38, 2), (4/30, 0), (8/30, 1), (12/30, 1), (15/30, 2))
        frames, delays = stickers._timeline(words, ['a', 'b', 'c'], 0, 16/30)
        self.assertEqual(frames, ['c', 'a', 'b', 'c'])
        self.assertEqual(delays, [133, 134, 233, 33])

    def test_broken_stream(self):
        for bad_index in (-1, 2, .5):
            with self.assertRaises(ValueError):
                stickers._timeline(_stream((0, 0), (.1, bad_index)), ['a', 'b'], 0, .2)
        with self.assertRaises(KeyError):
            stickers._timeline(_stream((0, 0), (.1, 1)), ['a', None], 0, .2)

    def test_local_animation(self):
        folder = DEFAULT / 'pc' if (DEFAULT / 'pc').is_dir() else DEFAULT
        if not (folder / '205c41d2f96dea56c3aa0fe07238da50.ys').exists():
            self.skipTest('Requires the PC 307/334 sticker for Thoth')
        inv = Inventory()
        key = inv.paths['dynamicsticker/1095_02@zh_cn.ys']
        row = stickers.index(inv)[key]
        self.assertEqual(row['hero'], '1095')
        self.assertEqual(row['frames'], 16)
        self.assertEqual(row['duration'], 2.4)
        self.assertEqual(row['delays'][-1], 400)
        self.assertEqual(row['cover'], inv.paths['textureconfig/chat/chatsticker/10197_00.ys'])
        with Image.open(BytesIO(stickers.webp(Library(inv), key))) as image:
            self.assertTrue(image.is_animated)
            self.assertEqual(image.info['loop'], 0)
            self.assertEqual(image.size, (240, 240))
            self.assertEqual(image.mode, 'RGBA')
            delays = []
            for frame in ImageSequence.Iterator(image):
                frame.load()
                delays.append(frame.info['duration'])
            self.assertEqual(delays, row['delays'])


if __name__ == '__main__':
    unittest.main()
