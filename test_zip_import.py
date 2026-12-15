import io
import os
import struct
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path

from archive_import import scan_inputs,numeric_order,materialize_ordered


def wav_bytes(value=300):
    f=io.BytesIO()
    with wave.open(f,'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(44100);w.writeframes(struct.pack('<h',value)*4410)
    return f.getvalue()


class ArchiveTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.zip=self.root/'tracks.zip'
    def tearDown(self):self.tmp.cleanup()
    def create_zip(self):
        with zipfile.ZipFile(self.zip,'w') as z:
            z.writestr('album/10 - Ten.wav',wav_bytes(10));z.writestr('album/2 - Two.wav',wav_bytes(2));z.writestr('1 - One.wav',wav_bytes(1));z.writestr('Bonus.wav',wav_bytes(9));z.writestr('cover.jpg',b'not audio');z.writestr('__MACOSX/._4 - Fake.wav',b'not audio')
    def test_numerical_sort_and_fidelity(self):
        self.create_zip();before=self.zip.read_bytes();items,warnings=scan_inputs([self.zip]);self.assertFalse(warnings);self.assertEqual(len(items),4)
        self.assertEqual([i.number for i in numeric_order(items)],[1,2,10,None]);self.assertEqual([i.number for i in numeric_order(items,True)],[10,2,1,None])
        ordered=numeric_order(items);ordered.insert(0,ordered.pop(2));paths,warnings=materialize_ordered(ordered,self.root/'cache');self.assertFalse(warnings);self.assertEqual([Path(p).name for p in paths],[i.name for i in ordered])
        with zipfile.ZipFile(self.zip) as z:
            for path,item in zip(paths,ordered):self.assertEqual(Path(path).read_bytes(),z.read(z.infolist()[item.entry_index]))
        self.assertEqual(self.zip.read_bytes(),before);self.assertEqual(materialize_ordered(ordered,self.root/'cache')[0],paths)
    def test_nested_duplicate_names_and_traversal(self):
        with zipfile.ZipFile(self.zip,'w') as z:z.writestr('../outside/02.wav',wav_bytes(2));z.writestr('another/02.wav',wav_bytes(5));z.writestr('C:/evil/02.wav',wav_bytes(7))
        items,_=scan_inputs([self.zip]);paths,errors=materialize_ordered(items,self.root/'cache');self.assertFalse(errors);self.assertEqual(len(set(paths)),3)
        for p in paths:self.assertTrue(Path(p).resolve().is_relative_to((self.root/'cache').resolve()))
        self.assertFalse((self.root/'outside').exists())
    def test_no_audio_and_invalid_zip(self):
        with zipfile.ZipFile(self.zip,'w') as z:z.writestr('cover.png',b'nope')
        items,errors=scan_inputs([self.zip]);self.assertEqual(items,[]);self.assertTrue(errors)
        self.zip.write_bytes(b'not zip');items,errors=scan_inputs([self.zip]);self.assertEqual(items,[]);self.assertTrue(errors)
    def test_changed_archive(self):
        self.create_zip();items,_=scan_inputs([self.zip]);self.zip.unlink()
        with zipfile.ZipFile(self.zip,'w') as z:z.writestr('other.wav',wav_bytes(99))
        paths,errors=materialize_ordered(items,self.root/'cache');self.assertEqual(paths,[]);self.assertTrue(errors)

if __name__=='__main__':unittest.main(verbosity=2)
