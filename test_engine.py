import unittest, tempfile, wave, struct, math, hashlib
from pathlib import Path
from engine import *

class AudioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bin=find_tools()
        if not cls.bin:raise unittest.SkipTest('FFmpeg not found')
        cls.temp=tempfile.TemporaryDirectory();cls.dir=Path(cls.temp.name)
        cls.wav=cls.dir/'source.wav';cls.data=b''.join(struct.pack('<hh',int(20000*math.sin(i*.036)),int(12000*math.cos(i*.031))) for i in range(88200))
        with wave.open(str(cls.wav),'wb') as w:w.setnchannels(2);w.setsampwidth(2);w.setframerate(44100);w.writeframes(cls.data)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_mp3_mix(self):
        def packets(path):
            return [p['data_hash'] for p in json.loads(checked([self.bin/'ffprobe.exe','-v','error','-show_packets','-show_data_hash','sha256','-of','json',path]))['packets']]
        tracks=[]
        for br in ('128k','320k'):
            src=self.dir/("Альбом '"+br+'.mp3')
            checked([self.bin/'ffmpeg.exe','-v','error','-i',self.wav,'-b:a',br,src])
            tracks.append(probe(self.bin,src))
        out=self.dir/'mix.mp3'
        export_mp3(self.bin,tracks,out)
        self.assertEqual(packets(out),packets(tracks[0].path)+packets(tracks[1].path))
        tracks[0].start=12000;tracks[0].end=55000
        export_mp3(self.bin,tracks,out)
        part=packets(out)[:-len(packets(tracks[1].path))]
        full=packets(tracks[0].path)
        self.assertEqual(part,full[full.index(part[0]):][:len(part)])
        self.assertFalse(mp3_ok([probe(self.bin,self.wav)]))
    def decode(self,p,codec='pcm_s16le',fmt='s16le'):
        return checked([self.bin/'ffmpeg.exe','-v','error','-i',p,'-map','0:a:0','-c:a',codec,'-f',fmt,'-'])
    def test_wav_exact(self):
        c=probe(self.bin,self.wav);self.assertEqual(c.samples,88200);c.start=1357;c.end=31429;out=self.dir/'trim.wav';checked(exact_command(self.bin,[c],out,'wav'));self.assertEqual(self.decode(out),self.data[c.start*4:c.end*4]);self.assertEqual(probe(self.bin,out).samples,c.end-c.start)
    def test_flac_exact(self):
        c=probe(self.bin,self.wav);c.start=55;c.end=23001;out=self.dir/'trim.flac';checked(exact_command(self.bin,[c],out,'flac'));self.assertEqual(self.decode(out),self.data[c.start*4:c.end*4])
    def test_concat_exact(self):
        a=probe(self.bin,self.wav);b=probe(self.bin,self.wav);a.start=123;a.end=34001;b.start=43900;b.end=80001;out=self.dir/'join.wav';checked(exact_command(self.bin,[a,b],out,'wav'));self.assertEqual(self.decode(out),self.data[a.start*4:a.end*4]+self.data[b.start*4:b.end*4]);self.assertEqual(probe(self.bin,out).samples,a.end-a.start+b.end-b.start)
    def test_mp3_exact_decoded(self):
        mp3=self.dir/'source.mp3';checked([self.bin/'ffmpeg.exe','-v','error','-y','-i',self.wav,'-c:a','libmp3lame','-b:a','192k',mp3]);c=probe(self.bin,mp3);original=self.decode(mp3,'pcm_f32le','f32le');self.assertEqual(len(original),c.samples*c.channels*4);c.start=1999;c.end=54688;out=self.dir/'mp3trim.wav';checked(exact_command(self.bin,[c],out,'wav'));self.assertEqual(self.decode(out,'pcm_f32le','f32le'),original[c.start*8:c.end*8]);self.assertEqual(probe(self.bin,out).samples,c.end-c.start)
        copy=self.dir/'copy.mp3';checked(copy_command(self.bin,c,copy));self.assertEqual(probe(self.bin,copy).codec,'mp3');self.assertGreater(probe(self.bin,copy).samples,0)
    def test_different_rates_blocked(self):
        a=probe(self.bin,self.wav);b=probe(self.bin,self.wav);b.rate=48000
        with self.assertRaises(ValueError):exact_command(self.bin,[a,b],self.dir/'bad.wav','wav')
    def test_24bit_flac(self):
        src=self.dir/'24.wav';checked([self.bin/'ffmpeg.exe','-v','error','-y','-f','lavfi','-i','sine=frequency=700:sample_rate=48000:duration=1','-c:a','pcm_s24le',src]);c=probe(self.bin,src);c.start=37;c.end=22222;raw=self.decode(src,'pcm_s24le','s24le');out=self.dir/'24.flac';checked(exact_command(self.bin,[c],out,'flac'));self.assertEqual(self.decode(out,'pcm_s24le','s24le'),raw[c.start*3:c.end*3]);self.assertEqual(probe(self.bin,out).rate,48000)
    def test_mixed_integer_float_concat(self):
        src=self.dir/'float.wav';checked([self.bin/'ffmpeg.exe','-v','error','-y','-i',self.wav,'-c:a','pcm_f32le',src]);a=probe(self.bin,self.wav);b=probe(self.bin,src);a.start=100;a.end=5000;b.start=200;b.end=9000;out=self.dir/'mixed.wav';checked(exact_command(self.bin,[a,b],out,'wav'));raw=self.decode(src,'pcm_f32le','f32le');self.assertEqual(self.decode(out,'pcm_f32le','f32le'),raw[a.start*8:a.end*8]+raw[b.start*8:b.end*8])

if __name__=='__main__':unittest.main(verbosity=2)
