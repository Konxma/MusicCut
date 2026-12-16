"""Continuous Windows preview. One device, bounded PCM queue and one decoder ahead."""
import array
import ctypes as ct
import subprocess
import threading
from collections import deque
from engine import FLAGS
from preferences import DEFAULT_FADE, MAX_FADE

RATE = 48000
FRAME = 8  # two float32 samples
BLOCK = RATE // 50
BLEND = RATE * DEFAULT_FADE // 1000

class Header(ct.Structure):
    _fields_ = [('data',ct.c_void_p),('size',ct.c_uint32),('recorded',ct.c_uint32),
                ('user',ct.c_size_t),('flags',ct.c_uint32),('loops',ct.c_uint32),
                ('next',ct.c_void_p),('reserved',ct.c_size_t)]

class WaveOutput:
    def __init__(self):
        import struct
        self.api = ct.WinDLL('winmm')
        self.handle = ct.c_void_p()
        self.pending = deque()
        fmt = struct.pack('<HHIIHHH',3,2,RATE,RATE*FRAME,FRAME,32,0)
        self.check(self.api.waveOutOpen(ct.byref(self.handle),-1,fmt,0,0,0))

    @staticmethod
    def check(code):
        if code: raise OSError('waveOut: %d' % code)

    def reap(self):
        while self.pending and self.pending[0][0].flags & 1:
            h,buf,_,_ = self.pending[0]
            self.check(self.api.waveOutUnprepareHeader(self.handle,ct.byref(h),ct.sizeof(h)))
            self.pending.popleft()

    def write(self,data,clip,offset):
        buf = ct.create_string_buffer(data)
        h = Header(ct.addressof(buf),len(data))
        args = self.handle,ct.byref(h),ct.sizeof(h)
        self.check(self.api.waveOutPrepareHeader(*args))
        try:
            self.check(self.api.waveOutWrite(*args))
        except Exception:
            self.api.waveOutUnprepareHeader(*args)
            raise
        self.pending.append((h,buf,clip,offset))

    def close(self):
        self.api.waveOutReset(self.handle)
        try: self.reap()
        finally: self.api.waveOutClose(self.handle)

def decode_command(folder,c,offset):
    # Explicit input -ss 0 discards the Opus pre-skip twice on some WebM files.
    seek=['-ss',f'{c.start/c.rate+offset:.9f}'] if c.start or offset else []
    return [str(folder/'ffmpeg.exe'),'-nostdin','-v','error',*seek,
            '-i',c.path,'-t',f'{c.length-offset:.9f}','-map','0:a:0','-vn','-ar',str(RATE),
            '-ac','2','-f','f32le','pipe:1']

def blend(tail,head,frames=BLEND):
    # Complementary smoothstep gains avoid an abrupt step or a peak boost.
    n=min(len(tail),len(head),frames*FRAME)//FRAME
    if n<2:return tail,head
    a=array.array('f',tail[-n*FRAME:])
    b=array.array('f',head[:n*FRAME])
    for i in range(n):
        x=i/(n-1)
        w=x*x*(3-2*x)
        for j in (2*i,2*i+1):a[j]+=(b[j]-a[j])*w
    return tail[:-n*FRAME]+a.tobytes(),head[n*FRAME:]

class Session:
    def __init__(self,folder,clips,offset,output=WaveOutput,fade_ms=DEFAULT_FADE):
        self.fade=RATE*min(MAX_FADE,max(0,fade_ms))//1000
        self.folder=folder
        self.order=tuple(clips)
        self.position=(clips[0],offset)
        self.cancel=threading.Event()
        self.children=set()
        self.lock=threading.Lock()
        self.error=None
        self.returncode=None
        self.thread=threading.Thread(target=self.run,args=(output,),daemon=True)
        self.thread.start()

    def following(self,c):
        order=self.order
        return next((order[i+1] for i,item in enumerate(order[:-1]) if item is c),None)

    def open(self,c,offset):
        p=subprocess.Popen(decode_command(self.folder,c,offset),creationflags=FLAGS,
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        with self.lock:
            self.children.add(p)
            if self.cancel.is_set():p.kill()
        return p

    def retire(self,p):
        if p.poll() is None:p.kill()
        p.stdout.close()
        p.wait()
        with self.lock:self.children.discard(p)

    @staticmethod
    def split(data,clip,pos):
        for start in range(0,len(data),BLOCK*FRAME):
            yield data[start:start+BLOCK*FRAME],clip,pos+start/FRAME/RATE

    def blocks(self):
        c,offset=self.position
        proc=self.open(c,offset)
        tail=b''
        while not self.cancel.is_set():
            ahead=future=None
            pos=offset
            # Keep at most half of short clips for each join.
            fade=min(self.fade,int((c.length-offset)*RATE/2))
            data=proc.stdout.read(max(BLOCK,fade)*FRAME)
            if not data:raise OSError('Empty audio: '+c.name)
            if tail:
                original=len(data)
                mixed,data=blend(tail,data,min(prevfade,fade))
                yield from self.split(mixed,prev,prevpos)
                pos+=(original-len(data))/FRAME/RATE
                tail=b''
            while not self.cancel.is_set():
                if c.length-pos<2:
                    nxt=self.following(c)
                    if nxt is not future:
                        if ahead:self.retire(ahead)
                        future=nxt
                        ahead=self.open(nxt,0) if nxt else None
                following=proc.stdout.read(BLOCK*FRAME)
                if not following:
                    tail,prev,prevpos,prevfade=data,c,pos,fade
                    break
                data+=following
                while len(data)>=(BLOCK+fade)*FRAME:
                    yield data[:BLOCK*FRAME],c,pos
                    pos+=BLOCK/RATE
                    data=data[BLOCK*FRAME:]
            if self.cancel.is_set():return
            if proc.wait()!=0:raise OSError('Decode failed: '+c.name)
            self.retire(proc)
            nxt=self.following(c)
            if ahead and nxt is not future:self.retire(ahead);ahead=None
            if not nxt:
                if tail:yield from self.split(tail,prev,prevpos)
                return
            c,offset,proc=nxt,0,ahead or self.open(nxt,0)

    def run(self,output):
        device=None
        try:
            last=self.position[0]
            device=output()
            def drain(limit):
                while not self.cancel.is_set():
                    device.reap()
                    if device.pending:
                        _,_,clip,offset=device.pending[0]
                        self.position=(clip,offset)
                    if len(device.pending)<limit:return
                    self.cancel.wait(.004)
            for data,c,pos in self.blocks():
                drain(18)
                if self.cancel.is_set():break
                device.write(data,c,pos)
                last=c
            if not self.cancel.is_set():
                drain(1)
                self.position=(last,last.length)
        except Exception as exc:
            if not self.cancel.is_set():self.error=str(exc)
        finally:
            try:
                if device:device.close()
            finally:
                for p in list(self.children):self.retire(p)
                self.returncode=int(bool(self.error))

    def terminate(self):
        self.cancel.set()
        with self.lock:
            for p in self.children:
                if p.poll() is None:p.kill()
        self.thread.join(.25)
