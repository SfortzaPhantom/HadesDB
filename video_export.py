"""Short-lived local MP4 encoder for WebGL renders and image sequences."""
from io import BytesIO
from secrets import token_hex
from tempfile import SpooledTemporaryFile
from threading import Lock, Timer
import time

from PIL import Image

from inventory import CACHE


class Video:
    def __init__(self,width,height,fps,frames):
        import av
        if not (all(type(v) is int for v in [width,height,fps,frames])
                and fps in (15,24,30,60) and 1 <= frames <= fps*600
                and 2 <= width <= 3840 and 2 <= height <= 3840 and width*height <= 3840*2160
                and width%2==height%2==0):
            raise ValueError('Invalid dimensions, frame count or frame rate')
        self.size=width,height
        self.end=frames
        self.index=0
        self.last=time.monotonic()
        self.file=SpooledTemporaryFile(max_size=12 << 20,dir=CACHE)
        self.mp4=av.open(self.file,mode='w',format='mp4')
        self.codec=self.mp4.add_stream('libx264',rate=fps)
        context=self.codec.codec_context
        context.width=width
        context.height=height
        context.pix_fmt='yuv420p'
        context.thread_count=4
        context.options={'crf':'17','preset':'veryfast'}
        self.av=av

    def append(self,data,start,count):
        if start!=self.index or count<1 or count>300 or start+count>self.end:
            raise ValueError('Unexpected frame sequence')
        with Image.open(BytesIO(data),formats=['JPEG','PNG']) as image:
            if image.size!=self.size:
                raise ValueError('Unexpected frame size')
            frame=self.av.VideoFrame.from_image(image.convert('RGB')).reformat(format='yuv420p')
        for _ in range(count):
            frame.pts=self.index
            for packet in self.codec.encode(frame):
                self.mp4.mux(packet)
            self.index+=1
        self.last=time.monotonic()
        if self.file.tell()>768 << 20:
            raise ValueError('This video exceeds 768 MB. Try a lower resolution.')

    def finish(self):
        if self.index!=self.end:
            raise ValueError('The video is missing frames')
        for packet in self.codec.encode():
            self.mp4.mux(packet)
        self.mp4.close()
        self.file.seek(0)
        return self.file

    def cancel(self):
        try:
            self.mp4.close()
        finally:
            self.file.close()


class Encoders:
    def __init__(self):
        self.lock=Lock()
        self.jobs={}

    def expire(self,key):
        with self.lock:
            job=self.jobs.get(key)
            if not job:
                return
            if time.monotonic()-job.last>120:
                self.jobs.pop(key).cancel()
                return
            self.schedule(key)

    def schedule(self,key):
        timer=Timer(125,self.expire,args=(key,))
        timer.daemon=True
        timer.start()

    def route(self,action,query,body):
        with self.lock:
            if action=='start':
                import json
                args=json.loads(body)
                if len(self.jobs)>=2:
                    raise ValueError('Two videos are already rendering. Please wait.')
                key=token_hex(16)
                self.jobs[key]=Video(args['width'],args['height'],args['fps'],args['frames'])
                self.schedule(key)
                return dict(key=key)
            key=query.get('key',[''])[0]
            job=self.jobs.get(key)
            if not job:
                if action=='cancel':
                    return {}
                raise ValueError('Export expired. Start a new export.')
            try:
                if action=='frame':
                    job.append(body,int(query['start'][0]),int(query.get('count',['1'])[0]))
                    return dict(index=job.index)
                if action=='finish':
                    file=job.finish()
                    self.jobs.pop(key)
                    return file
                if action=='cancel':
                    self.jobs.pop(key).cancel()
                    return {}
                raise ValueError('Unsupported export request')
            except Exception:
                if key in self.jobs:
                    self.jobs.pop(key).cancel()
                raise
