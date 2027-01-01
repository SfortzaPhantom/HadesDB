"""Self-contained CRI directory, recording import, and English voice pack checks."""
from io import BytesIO
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

import av

import audio_media as audio
from cutscene_export import play_movie
from inventory import Inventory
from tests.test_movie_media import _test_cutscene


def _wav(value=200):
    result = BytesIO()
    with wave.open(result, 'wb') as sound:
        sound.setparams((1, 2, 16000, 0, 'NONE', ''))
        sound.writeframes(struct.pack('<hhh', value, -value, 0) * 1000)
    return result.getvalue()


def _awb(waves):
    # AFS2 test bank with non-sequential wave IDs and an aligned payload.
    count = len(waves)
    header = struct.pack('<4sBBHIHH', b'AFS2', 2, 4, 2, count, 32, 0)
    ids = b''.join(struct.pack('<H', n * 2 + 5) for n in range(count))
    start = len(header) + len(ids) + (count + 1) * 4
    offsets = struct.pack('<I', start)
    payload = bytearray()
    for data in waves:
        payload.extend(b'\0' * (-(start + len(payload)) % 32))
        payload.extend(data)
        offsets += struct.pack('<I', start + len(payload))
    return header + ids + offsets + payload


def _table(values):
    """Single-row @UTF table with uint16, UTF-8 string and blob columns."""
    names = bytearray(b'Example\0')
    columns, row, blobs = bytearray(), bytearray(), bytearray()
    for name, value in values.items():
        kind = 2 if isinstance(value, int) else 10 if isinstance(value, str) else 11
        columns.extend(struct.pack('>BI', 0x50 + kind, len(names)))
        names.extend(name.encode() + b'\0')
        if kind == 2:
            row.extend(struct.pack('>H', value))
        elif kind == 10:
            row.extend(struct.pack('>I', len(names)))
            names.extend(value.encode() + b'\0')
        else:
            row.extend(struct.pack('>II', len(blobs), len(value)))
            blobs.extend(value)
    rows = 24 + len(columns)
    strings = rows + len(row)
    data = strings + len(names)
    return struct.pack('>4sIIIIIHHI', b'@UTF', data + len(blobs), rows, strings, data,
                       0, len(values), len(row), 1) + columns + row + names + blobs


def _acb(bank, streamed=False):
    fields = {'CueNameTable': _table(dict(CueIndex=0, CueName='voice_0001')),
              'CueTable': _table(dict(ReferenceType=1, ReferenceIndex=0)),
              'WaveformTable': _table(dict(Streaming=int(streamed), MemoryAwbId=5, StreamAwbId=5))}
    if streamed:
        fields['StreamAwbAfs2Header'] = _table(dict(Header=bank[:26]))
    else:
        fields['AwbFile'] = bank
    return _table(fields)


class AudioTests(unittest.TestCase):
    def test_adx_footer_does_not_count_as_missing_audio(self):
        encoded = BytesIO()
        with av.open(encoded, 'w', format='adx') as output:
            stream = output.add_stream('adpcm_adx', rate=48000)
            stream.cctx.layout = 'stereo'
            frame = av.AudioFrame(format='s16', layout='stereo', samples=48000)
            frame.sample_rate = 48000
            frame.planes[0].update(bytes(frame.planes[0].buffer_size))
            output.mux(stream.encode(frame))
            output.mux(stream.encode())
        encoded.seek(0)
        with wave.open(BytesIO(audio._pcm(encoded))) as result:
            self.assertEqual(result.getnframes(), 48000)
            self.assertEqual(result.getframerate(), 48000)
        # A corrupt or unrecognized footer must not be decoded after the authored end.
        padded = BytesIO(encoded.getvalue() + bytes([255]) * 144)
        with wave.open(BytesIO(audio._pcm(padded))) as result:
            self.assertEqual(result.getnframes(), 48000)
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        for module in ('audio_media', 'cutscene_export', 'inventory'):
            self.enterContext(patch(module + '.CACHE', self.root / 'cache'))
        for module in ('audio_media', 'cutscene_export'):
            self.enterContext(patch(module + '.ROOT', self.root))
        self.inv = SimpleNamespace(base=self.root, entries={}, paths={}, names={},
                                   region='global', build=213,
                                   asset_path=lambda key: self.root / (key + '.ys'))

    def install(self, name, data):
        key = f'{len(self.inv.entries):032x}'
        self.inv.entries[key] = dict(format=data[:4].hex())
        self.inv.paths[name] = key
        self.inv.names[key] = name
        self.inv.asset_path(key).write_bytes(data)
        return key

    def test_wave_ids_names_and_decoded_samples(self):
        original = _acb(_awb([_wav(145), _wav(270)]))
        key = self.install('voice_001.acb', original)
        fields = audio.info(self.inv, key)
        self.assertEqual(fields['audioTracks'], 2)
        self.assertEqual([t['waveId'] for t in fields['tracks']], [5, 7])
        self.assertEqual(fields['tracks'][0]['name'], 'voice_0001')
        self.assertEqual(audio.convert_audio(self.inv, key, 0), _wav(145))
        self.assertEqual(audio.convert_audio(self.inv, key, 1), _wav(270))
        self.assertEqual(self.inv.asset_path(key).read_bytes(), original)
        for track in (-1, 2, '0', True):
            with self.assertRaises(KeyError):
                audio.convert_audio(self.inv, key, track)

    def test_external_header_and_truncated_banks(self):
        bank = _awb([_wav()])
        key = self.install('Voice/en/line_0001.acb', _acb(bank, True))
        self.assertIn('AWB', audio.info(self.inv, key)['audioError'])
        other = self.install('Voice/en/line_0001.awb', _awb([_wav(), _wav()]))
        self.assertEqual(audio.linked_awb(self.inv, key), '')
        self.inv.asset_path(other).write_bytes(bank)
        self.assertEqual(audio.linked_awb(self.inv, key), other)
        self.assertEqual(audio.info(self.inv, key)['awbKey'], other)
        self.assertEqual(audio.convert_audio(self.inv, key), _wav())
        self.inv.asset_path(other).write_bytes(bank[:-1])
        self.assertEqual(audio.info(self.inv, key)['tracks'], [])
        with self.assertRaises(ValueError):
            audio.convert_audio(self.inv, key)

    def test_uploaded_acb_resolves_only_identical_installed_bank(self):
        bank = _awb([_wav()])
        content = _acb(bank, True)
        key = self.install('Voice/en/line_0001.acb', content)
        awb = self.install('Voice/en/line_0001.awb', bank)
        upload = self.root / 'upload'
        upload.write_bytes(content)
        self.assertEqual(audio.installed_companion(upload, 'line_0001.acb', self.inv), self.inv.asset_path(awb))
        self.assertIsNone(audio.installed_companion(upload, '../line_0001.acb', self.inv))
        upload.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
        self.assertIsNone(audio.installed_companion(upload, 'line_0001.acb', self.inv))
        self.assertEqual(self.inv.asset_path(key).read_bytes(), content)

    def test_hca_passes_awb_subkey_and_checks_authored_sample_count(self):
        data = (b'HCA\0' + struct.pack('>HH', 768, 48) + b'fmt\0' +
                struct.pack('>IIHH', (2 << 24) | 48000, 48, 128, 1024) +
                b'comp' + struct.pack('>H', 8) + bytes(8) + b'ciph\x00\x38' + bytes(4 + 8 * 48))
        bank = bytearray(_awb([data]))
        struct.pack_into('<H', bank, 14, 321)
        key = self.install('voices.awb', bank)
        wave_info = audio.info(self.inv, key)['tracks'][0]
        self.assertEqual((wave_info['sampleRate'], wave_info['duration']), (48000, 1.0))
        self.assertEqual(wave_info['cipher'], 56)

        def decode(file, key, subkey):
            self.assertEqual((file.read(), key, subkey), (data, 123, 321))
            result = BytesIO()
            with wave.open(result, 'wb') as sound:
                sound.setparams((2, 2, 48000, 0, 'NONE', ''))
                sound.writeframes(bytes(48000 * 4))
            return result.getvalue()

        with patch('audio_media.hca_key', return_value=123), patch('hca_runtime.decode', side_effect=decode):
            with wave.open(BytesIO(audio.convert_audio(self.inv, key))) as result:
                self.assertEqual(result.getnframes(), 48000)
        with patch('hca_runtime.decode', return_value=_wav()), self.assertRaisesRegex(ValueError, 'header'):
            audio.convert_audio(self.inv, key)
        with patch('hca_runtime.decode', side_effect=ValueError('Failed to decode HCA')):
            with self.assertRaisesRegex(ValueError, 'decode'):
                audio.convert_audio(self.inv, key)
            with self.assertRaisesRegex(ValueError, 'decode'):
                audio.import_media(self.inv, key, 0, 'hca', BytesIO(data), len(data))

    def test_hca_key_options_and_validation(self):
        with patch.dict('os.environ', {'HADES_HCA_KEY': '0x123456789abcdef0'}):
            self.assertEqual(audio.hca_key(), 0x123456789abcdef0)
            self.assertEqual(audio.hca_options(321), dict(hca_lowkey=str(0x9abcdef0),
                             hca_highkey=str(0x12345678), hca_subkey='321'))
        for value in ('0', '-1', 'invalid', str(1 << 64)):
            with patch.dict('os.environ', {'HADES_HCA_KEY': value}), self.assertRaises(ValueError):
                audio.hca_key()

    def test_import_atomicity_and_build_isolation(self):
        original = _awb([_wav()])
        key = self.install('example.awb', original)
        replacement = _wav(812)
        for content, length in ((replacement[:-128], len(replacement) - 128),
                                (replacement[:10], len(replacement)), (b'', 0)):
            with self.assertRaises(ValueError):
                audio.import_media(self.inv, key, 0, 'wav', BytesIO(content), length)
        with self.assertRaises(ValueError):
            audio.import_media(self.inv, key, 0, '../wav', BytesIO(replacement), len(replacement))
        with self.assertRaises(KeyError):
            audio.import_media(self.inv, key, 1, 'wav', BytesIO(replacement), len(replacement))
        self.assertFalse(list(self.root.rglob('*.wav')))
        result = audio.import_media(self.inv, key, 0, 'wav', BytesIO(replacement), len(replacement))
        self.assertEqual(result['sourceKind'], 'WAV')
        self.assertEqual(audio.convert_audio(self.inv, key), replacement)
        with self.assertRaises(FileExistsError):
            audio.import_media(self.inv, key, 0, 'wav', BytesIO(replacement), len(replacement))
        self.assertEqual(self.inv.asset_path(key).read_bytes(), original)
        self.inv.build = 214
        self.assertEqual(audio.convert_audio(self.inv, key), _wav())

    def test_movie_and_independent_soundtrack(self):
        video = _test_cutscene()
        key = self.install('SofdecAsset/story/story_0001.usm', video)
        self.assertEqual(audio.info(self.inv, key)['tracks'][0]['codec'], 'ADX')
        with wave.open(BytesIO(audio.convert_audio(self.inv, key))) as track:
            self.assertEqual(track.getnframes(), 48000)
        with self.assertRaises(ValueError):
            audio.import_media(self.inv, key, None, 'usm', BytesIO(video[:-100]), len(video) - 100)
        self.assertFalse(list(self.root.rglob('*.mp4')))
        result = audio.import_media(self.inv, key, None, 'usm', BytesIO(video), len(video))
        self.assertEqual(result['sourceKind'], 'MP4')
        with play_movie(self.inv, key) as handle:
            self.assertEqual(handle.read(), (self.root / 'movies/global/213' / (key + '.mp4')).read_bytes())
        self.assertEqual(audio.info(self.inv, key)['tracks'][0]['codec'], 'AAC')
        self.assertEqual(self.inv.asset_path(key).read_bytes(), video)
        self.assertFalse(list(self.root.rglob('*.part')))

    def test_global_english_voice_build_and_path_boundaries(self):
        base = self.root / 'StreamingAssets/Windows'
        base.mkdir(parents=True)
        folder = base.parent / 'Voice/en'
        (folder / 'b/b').mkdir(parents=True)
        main, voice = 'a' * 32, 'b' * 32
        (base / 'assethash_en_293_213_data.bytes').write_text(json.dumps(dict(
            appVersion=293, buildCode=213, assetHashList=[f'config.ys|{main}|4'])))
        (base / (main + '.ys')).write_bytes(b'data')
        (folder / 'b/b' / (voice + '.ys')).write_bytes(b'@UTF')
        (folder / (main + '.ys')).write_bytes(b'@UTF')
        path = folder / 'voice_hash_en_29300213.bytes'
        content = dict(versionName='en', version=29300213, assetHashList=[
            f'collision.acb|{main}|4', f'../bad.acb|{voice}|4', f'voice_0001.acb|{voice}|4'])
        (folder / 'voice_hash_en_29300213_temp.bytes').write_text(json.dumps(content))
        self.assertNotIn(voice, Inventory(base).entries)
        for version in (29300212, 29400213):
            path.write_text(json.dumps(dict(content, version=version)))
            self.assertNotIn(voice, Inventory(base).entries)
        path.write_text(json.dumps(content))
        inv = Inventory(base)
        self.assertEqual(inv.paths, {'config.ys': main, 'Voice/en/voice_0001.acb': voice})
        self.assertEqual(inv.names[voice], 'Voice/en/voice_0001.acb')
        self.assertEqual(inv.source_root(voice), base.parent)
        self.assertEqual(inv.relative_source(voice).as_posix(), f'Voice/en/b/b/{voice}.ys')
        self.assertEqual(inv.source_root(main), base)
        self.assertEqual(inv.relative_source(main), Path(main + '.ys'))
        self.assertEqual(inv.asset_path(main).read_bytes(), b'data')


@unittest.skipUnless(os.environ.get('HADES_TEST_GLOBAL_CACHE'), 'Global game cache not specified')
class InstalledAudioTests(unittest.TestCase):
    def test_aether_gazer_encrypted_voice(self):
        inv = Inventory(os.environ['HADES_TEST_GLOBAL_CACHE'], region='global')
        key = inv.paths['Voice/en/story_v_chess_62204.acb']
        info = audio.info(inv, key)
        self.assertEqual(info['tracks'][0]['cipher'], 56)
        self.assertTrue(info['awbKey'])
        with wave.open(BytesIO(audio.convert_audio(inv, key))) as decoded:
            duration = decoded.getnframes() / decoded.getframerate()
            self.assertAlmostEqual(duration, info['tracks'][0]['duration'], places=3)
            self.assertTrue(any(decoded.readframes(decoded.getnframes())))
