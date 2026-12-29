from io import BytesIO
import json
import unittest

import av
from PIL import Image

from video_export import Encoders, Video


class RenderTest(unittest.TestCase):
    def setUp(self):
        frame=BytesIO()
        Image.new('RGB',(64,48),(12,34,56)).save(frame,'PNG')
        self.image=frame.getvalue()
        self.api=Encoders()
        args=dict(width=64,height=48,fps=24,frames=4)
        self.key=self.api.route('start',{},json.dumps(args))['key']
        self.query={'key':[self.key],'start':['0'],'count':['4']}

    def tearDown(self):
        self.api.route('cancel',self.query,b'')

    def test_mp4(self):
        self.assertEqual(self.api.route('frame',self.query,self.image),dict(index=4))
        with self.api.route('finish',self.query,b'') as file:
            with av.open(file,mode='r') as mp4:
                self.assertEqual(mp4.streams.video[0].codec_context.name,'h264')
                self.assertEqual(len(list(mp4.decode(video=0))),4)
        self.assertFalse(self.api.jobs)

    def test_invalid_frame(self):
        with self.assertRaises(ValueError):
            self.api.route('frame',dict(self.query,start=['1']),self.image)
        self.assertFalse(self.api.jobs)

    def test_invalid_dimensions(self):
        with self.assertRaises(ValueError):
            Video(65,49,60,10)

    def test_no_partial_output(self):
        with self.assertRaises(ValueError):
            self.api.route('finish',self.query,b'')
        self.assertFalse(self.api.jobs)
