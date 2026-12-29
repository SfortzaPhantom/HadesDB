"""Image export checks independent of a particular local game build."""
from io import BytesIO
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

from PIL import Image, JpegImagePlugin

import archive
from models import Library


KEY = 'b' * 32


def resource(name, kind, pixels):
    item = SimpleNamespace(image=pixels, m_Width=pixels.width, m_Height=pixels.height)
    return SimpleNamespace(type=SimpleNamespace(name=kind), read=lambda: item, peek_name=lambda: name)


class ImageDownloadTest(unittest.TestCase):
    def setUp(self):
        image = Image.new('RGBA', (48, 23), (20, 40, 100, 0))
        image.paste((20, 40, 100, 128), (16, 0, 32, 23))
        image.paste((20, 40, 100, 255), (32, 0, 48, 23))
        self.objects = {
            -7: resource('Diffuse', 'Texture2D', image),
            42: resource('Icon', 'Sprite', image.crop((16, 0, 48, 13))),
        }
        self.lib = Library(SimpleNamespace(
            entries={KEY: {'counts': {'28': 1}}}, names={KEY: 'textureconfig/character/portrait/1084.ys'}))
        self.lib.bundle = lambda key: SimpleNamespace(objects=self.objects)

    def test_jpeg_and_png_exports(self):
        for kind, png, ref, filename, num in (
                ('jpeg', 'image', KEY, '1084', -7),
                ('texture-jpeg', 'texture', KEY + '/-7', 'Diffuse', -7),
                ('sprite-jpeg', 'sprite', KEY + '/42', 'Icon', 42)):
            with self.subTest(kind=kind):
                original = self.objects[num].read().image
                pixels = original.tobytes()
                name, data = archive.resolve_download(self.lib, f'{kind}/{ref}')
                self.assertEqual(name, filename + '.jpg')
                with Image.open(BytesIO(data)) as picture:
                    self.assertEqual((picture.format, picture.mode, picture.size), ('JPEG', 'RGB', original.size))
                    self.assertEqual(JpegImagePlugin.get_sampling(picture), 0)
                    for x in range(8, picture.width, 16):
                        r, g, b, alpha = original.getpixel((x, 7))
                        expected = [(value * alpha + 245 * (255 - alpha)) / 255 for value in (r, g, b)]
                        for actual, target in zip(picture.getpixel((x, 7)), expected):
                            self.assertAlmostEqual(actual, target, delta=3)
                name, data = archive.resolve_download(self.lib, f'{png}/{ref}')
                self.assertEqual(name, filename + '.png')
                with Image.open(BytesIO(data)) as picture:
                    self.assertEqual((picture.format, picture.mode, picture.size), ('PNG', 'RGBA', original.size))
                    self.assertEqual(picture.tobytes(), pixels)

    def test_native_dimensions_and_grayscale_alpha(self):
        for mode, value in (('RGB', (40, 60, 120)), ('LA', (0, 0))):
            with self.subTest(mode=mode):
                # Longer than the usual preview and model texture limits.
                image = Image.new(mode, (8200, 4), value)
                self.objects[-7] = resource('Map', 'Texture2D', image)
                _, data = archive.resolve_download(self.lib, 'jpeg/' + KEY)
                with Image.open(BytesIO(data)) as result:
                    self.assertEqual(result.size, image.size)
                    if mode == 'LA':
                        self.assertEqual(result.getpixel((0, 0)), (245, 245, 245))

    def test_invalid_token_or_object(self):
        for token in ('jpeg/' + KEY + '/-7', 'texture-jpeg/' + KEY, 'sprite-jpeg/' + KEY,
                      'sprite-jpeg/' + KEY + '/-7', 'texture-jpeg/' + KEY + '/42',
                      'jpeg/../test', 'original-jpeg/' + KEY, 'jpeg/' + KEY + '.ys'):
            with self.subTest(token=token), self.assertRaises(ValueError):
                archive.resolve_download(self.lib, token)
        self.lib.inv.entries[KEY]['counts']['28'] = 2
        with self.assertRaises(KeyError):
            archive.resolve_download(self.lib, 'jpeg/' + KEY)

    def test_mixed_zip_selection(self):
        selection = [{'id': token, 'label': 'Artwork'} for token in (
            'jpeg/' + KEY, 'texture-jpeg/' + KEY + '/-7', 'sprite-jpeg/' + KEY + '/42', 'image/' + KEY)]
        with archive.write_selection(self.lib, selection) as body, ZipFile(body) as result:
            self.assertIsNone(result.testzip())
            self.assertEqual(result.namelist(), ['Artwork.jpg', 'Artwork_2.jpg', 'Artwork_3.jpg', 'Artwork.png'])
            for item, name in zip(selection, result.namelist()):
                self.assertEqual(result.read(name), archive.resolve_download(self.lib, item['id'])[1])


if __name__ == '__main__':
    unittest.main()
