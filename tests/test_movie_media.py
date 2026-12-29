from io import BytesIO
import json
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import av
import numpy as np

from cutscene_export import convert_movie, movie_source, source_kind
from inventory import DEFAULT
from movie_media import appearance, info


def _chunk(kind, payload=b'', role=1, track=0):
    return struct.pack('>4sIHHB2xB16x', kind, len(payload) + 24, 24, 0, track, role) + payload


def _movie(rate=24000):
    ivf = struct.pack('<4sHH4sHHIIII', b'DKIF', 0, 32, b'VP90', 1920, 1080, rate, 1000, 144, 0)
    return (_chunk(b'CRID', b'@SFA DKIF fake metadata')
            + _chunk(b'@SFV') + _chunk(b'@SFA', track=0) + _chunk(b'@SFA', track=1)
            + _chunk(b'@SFA', role=2) + _chunk(b'@SFV', ivf, role=0))


def _usm_table(name, fields):
    """Minimal single-row @UTF table with unsigned integer columns."""
    names = bytearray(name.encode() + b'\0')
    columns = bytearray()
    row = bytearray()
    for key, value in fields.items():
        columns.extend(struct.pack('>BI', 0x54, len(names)))
        names.extend(key.encode() + b'\0')
        row.extend(struct.pack('>I', value))
    rows_at = 24 + len(columns)
    names_at = rows_at + len(row)
    length = names_at + len(names)
    header = struct.pack('>4sIIIIIHHI', b'@UTF', length, rows_at, names_at, length,
                         0, len(fields), len(row), 1)
    return header + columns + row + names


def _test_cutscene():
    """One second of generated gray levels and stereo silence in an actual USM."""
    video = BytesIO()
    with av.open(video, 'w', format='ivf') as output:
        stream = output.add_stream('libvpx-vp9', rate=24)
        stream.cctx.width, stream.cctx.height = 64, 32
        stream.cctx.pix_fmt = 'yuv420p'
        for i in range(24):
            image = np.full((32, 64, 3), i * 10, dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(image, format='rgb24')
            frame.pts = i
            output.mux(stream.encode(frame))
        output.mux(stream.encode())
    audio = BytesIO()
    with av.open(audio, 'w', format='adx') as output:
        stream = output.add_stream('adpcm_adx', rate=48000)
        stream.cctx.layout = 'stereo'
        silence = av.AudioFrame.from_ndarray(np.zeros((1, 96000), dtype=np.int16),
                                             format='s16', layout='stereo')
        silence.sample_rate = 48000
        output.mux(stream.encode(silence))
        output.mux(stream.encode())

    video_info = dict(width=64, height=32, mpeg_codec=9, total_frames=24, framerate_n=24, framerate_d=1)
    audio_info = dict(audio_codec=2, sampling_rate=48000, total_samples=48000, num_channels=2)
    data = bytearray(_chunk(b'CRID', _usm_table('CRIUSF_DIR_STREAM', dict(stmid=0))))
    data.extend(_chunk(b'@SFV', _usm_table('VIDEO_HDRINFO', video_info)))
    data.extend(_chunk(b'@SFA', _usm_table('AUDIO_HDRINFO', audio_info)))
    adx = audio.getvalue()
    data.extend(_chunk(b'@SFA', adx[:36], role=0))
    data.extend(_chunk(b'@SFA', adx[36:-18], role=0))
    ivf = video.getvalue()
    offset = 32
    while offset < len(ivf):
        size = struct.unpack_from('<I', ivf, offset)[0]
        end = offset + 12 + size
        data.extend(_chunk(b'@SFV', ivf[0 if offset == 32 else offset:end], role=0))
        offset = end
    return data


class MovieTests(unittest.TestCase):
    def test_convert_usm_and_mp4(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'movie.ys'
            source = _test_cutscene()
            path.write_bytes(source)
            copy = path.with_suffix('.mp4')
            with convert_movie(path) as result:
                copy.write_bytes(result.read())
            self.assertTrue(result.closed)
            self.assertEqual(path.read_bytes(), source)
            with av.open(copy) as movie:
                self.assertEqual([s.cctx.name for s in movie.streams], ['h264', 'aac'])
                frames = list(movie.decode(video=0))
                self.assertEqual(len(frames), 24)
                self.assertGreater(frames[-1].to_ndarray().mean(), frames[0].to_ndarray().mean())
            with av.open(copy) as movie:
                self.assertEqual(sum(f.samples for f in movie.decode(audio=0)), 48000)
            with convert_movie(copy) as result, av.open(result) as movie:
                self.assertEqual(len(list(movie.decode(video=0))), 24)
            path.write_bytes(source[:-100])
            with self.assertRaises(ValueError), convert_movie(path):
                self.fail('Partial cutscene was accepted')

    def test_cutscene_lookup(self):
        with tempfile.TemporaryDirectory() as folder, patch('cutscene_export.ROOT', Path(folder)):
            key = 'a' * 32
            logical = 'SofdecAsset/story/story_1010910.usm'
            base = Path(folder) / 'pc'
            base.mkdir()
            source = base / (key + '.ys')
            source.touch()
            inv = SimpleNamespace(base=base, entries={key: {}}, names={key: logical},
                                  asset_path=lambda ident: base / (ident + '.ys'))
            self.assertEqual(movie_source(inv, key), source)
            self.assertEqual(source_kind(inv, key), 'USM')
            other = source.with_suffix('.webm')
            other.touch()
            self.assertEqual(movie_source(inv, key), other)
            copy = (Path(folder) / 'movies' / logical).with_suffix('.mp4')
            copy.parent.mkdir(parents=True)
            copy.touch()
            self.assertEqual(movie_source(inv, key), copy)
            self.assertEqual(source_kind(inv, key), 'MP4')
            inv.names[key] = '../escape.usm'
            with self.assertRaises(ValueError):
                movie_source(inv, key)

    def test_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'movie.ys'
            path.write_bytes(_movie())
            self.assertEqual(info(path), dict(width=1920, height=1080, codec='VP9', duration=6,
                                              audioTracks=2, fps=24, frames=144))
            self.assertEqual(path.read_bytes(), _movie())

    def test_missing_and_invalid(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'movie.ys'
            self.assertEqual(info(path), {})
            for content in [b'', b'CRID', _movie(0), _movie()[:-1], _movie()[32:],
                            b'CRID' + b'\0' * 40 + _movie()]:
                path.write_bytes(content)
                self.assertEqual(info(path), {})

    def test_distinguishes_chapter_and_skin_ids(self):
        paths = {
            'function/draw/1076_skin02_start.usm': '107602',
            'function/dlc/109503_login.usm': '109503',
            'activity/activity_4_3_07_1139_start.usm': '1139',
            'function/pool/pool_1166.usm': '1166',
            'story/story_210840112_2.usm': '1084',
            'story/story_1031963.usm': '',
            'story/101161101.usm': '',
            'activity/activity_4_3_game_40301.usm': '',
            'function/draw/1016_start.ys': '',
            'unrelated/1084.usm': '',
        }
        for path, expected in paths.items():
            with self.subTest(path=path):
                self.assertEqual(appearance('SofdecAsset/' + path), expected)

    def test_local_pc_build(self):
        folder = DEFAULT / 'pc' if (DEFAULT / 'pc').is_dir() else DEFAULT
        manifest = next(folder.glob('assethash_307_334_*.bytes'), None)
        if not manifest:
            self.skipTest('Requires a PC 307/334 cache')
        lines = json.loads(manifest.read_text('utf-8-sig'))['assetHashList']
        movies = {logical: folder / (key + '.ys') for line in lines
                  for logical, key, *_ in [line.split('|')] if logical.endswith('.usm')}
        if not all(path.exists() for path in movies.values()):
            self.skipTest('Requires downloaded PC 307/334 movies')
        self.assertEqual(len(movies), 302)
        self.assertEqual(sum(bool(appearance(k)) for k in movies), 203)
        for name, file in movies.items():
            with self.subTest(path=name):
                header = info(file)
                self.assertTrue(header)
                self.assertGreater(header['duration'], 0)
                self.assertEqual(header['codec'], 'VP9')
        self.assertEqual(info(movies['SofdecAsset/story/story_1031927.usm']),
                         dict(width=2340, height=1080, fps=24, frames=11112,
                              duration=463, audioTracks=2, codec='VP9'))
