"""Offline regression checks. Fixtures are short, locally generated audio files."""
from pathlib import Path
from types import SimpleNamespace
import gc
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image
from engine import find_tools, checked, probe
from test_player import make_wave, StubSession
from musiccut import App
from player import Player
import player_art as art
import player_library as library
import preferences as prefs
import storage
import link_engine as net


class Files(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for p in (patch.object(prefs,'path',self.root/'prefs.json'),
                  patch.object(net,'ROOT',self.root),
                  patch.dict(os.environ,MUSICCUT_IMPORT_CACHE=str(self.root/'extracted'))):
            p.start();self.addCleanup(p.stop)
        storage.set_root(self.root/'collection')
        self.bin=find_tools()
        self.src=make_wave(self.root/'зразок.wav')
        self.image=self.root/'art.png'
        Image.new('RGBA',(173,159),(90,174,33,120)).save(self.image)
        self.ctrl=net.Control()
        self.addCleanup(self.ctrl.cancel)

    def audio_hash(self,path):
        return checked([self.bin/'ffmpeg.exe','-v','error','-i',path,'-map','0:a:0','-c:a','copy','-f','hash','-'])

    def test_native_formats_and_webm_keep_audio_packets(self):
        for ext in ('.mp3','.flac','.wav','.m4a','.ogg','.opus','.webm'):
            with self.subTest(ext=ext):
                src=self.src.with_suffix(ext)
                if ext!='.wav':checked([self.bin/'ffmpeg.exe','-v','error','-i',self.src,src])
                before=src.read_bytes()
                c=probe(self.bin,src,quick=True)
                art.change(src,self.image,self.ctrl)
                dest=self.root/('out'+ext+art.extension(c))
                art.save_copy(self.bin,c,dest,self.ctrl)
                self.assertEqual(src.read_bytes(),before)
                self.assertEqual(self.audio_hash(src),self.audio_hash(dest))
                self.assertEqual(art.embedded(dest),art.cover_path(src).read_bytes())
                self.assertEqual(art.preview(dest)[0].size,(112,112))
                if ext=='.webm':self.assertEqual(dest.suffix,'.opus')

    def test_cover_reset_prevents_overwrite_and_respects_cuts(self):
        c=probe(self.bin,self.src)
        c.start=125;c.end-=210
        art.change(self.src,self.image,self.ctrl)
        output=self.root/'cut.wav'
        art.save_copy(self.bin,c,output,self.ctrl)
        self.assertEqual(probe(self.bin,output).samples,c.end-c.start)
        with self.assertRaises(FileExistsError):art.save_copy(self.bin,c,output,self.ctrl)
        with self.assertRaises(FileExistsError):art.save_copy(self.bin,c,self.src,self.ctrl)
        jpg=self.root/'cover.jpg'
        art.save_copy(self.bin,c,jpg,self.ctrl,picture=True)
        self.assertEqual(jpg.read_bytes(),art.embedded(output))
        art.change(self.src,None,self.ctrl)
        self.assertEqual(art.preview(self.src),(None,False))
        self.assertFalse(list(self.root.glob('.musiccut-art-*')))

    def test_invalid_cover_and_cancel_leave_original_intact(self):
        art.change(self.src,self.image,self.ctrl)
        before=art.cover_path(self.src).read_bytes()
        self.image.write_bytes(b'broken')
        with self.assertRaises(ValueError):art.change(self.src,self.image,self.ctrl)
        with patch.object(art,'MAX_PIXELS',30):
            with self.assertRaises(ValueError):art.decode(before,112)
        self.assertEqual(before,art.cover_path(self.src).read_bytes())
        self.ctrl.cancel()
        with self.assertRaises(net.Stop):
            art.save_copy(self.bin,probe(self.bin,self.src),self.root/'cancel.wav',self.ctrl)
        self.assertFalse((self.root/'cancel.wav').exists())

    def test_custom_download_picture_survives_resume(self):
        data=art.jpeg(self.image.read_bytes())
        t=net.Track('Зразок',custom_picture=net.store_picture(data))
        batch=net.Batch([t],self.bin,'Original','folder',self.root/'saved',1,net.DEFAULT)
        batch.cleanup()
        uid,row=next(net.read_history())
        restored=net.Batch.resume(uid,row,self.bin)
        try:
            with patch.object(net,'artwork',side_effect=AssertionError('unexpected network')):
                self.assertEqual(net.track_artwork(restored.tracks[0],{},restored.ctrl),data)
            with self.assertRaises(ValueError):net.chosen_picture('../file.jpg')
        finally:restored.cleanup()

    def test_downloads_old_folders_filter_and_dedup(self):
        album=storage.root()/'Downloads'/'Album'
        album.mkdir(parents=True)
        song=make_wave(album/'one.wav')
        old=make_wave(self.root/'custom.wav')
        (album/'readme.txt').write_text('skip')
        batch=net.Batch([net.Track('First'),net.Track('Second'),net.Track('Missing')],self.bin,
                         'Original','folder',self.root,1,net.DEFAULT)
        batch.results={2:old,1:song,3:self.root/'gone.wav'}
        batch.save();batch.cleanup()
        extra=make_wave(album/'02.wav')
        rows=library.downloads(threading.Event())
        self.assertEqual([r.item for r in rows],[song,old,extra])
        self.assertEqual([r.title for r in rows],['First','Second','02'])
        with self.assertRaises(OSError):library.recycle(album/'readme.txt')
        self.assertTrue((album/'readme.txt').is_file())


class Window(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        for p in (patch.object(prefs,'path',self.root/'prefs.json'),
                  patch.object(net,'ROOT',self.root),patch('player.Session',StubSession),
                  patch.dict(os.environ,MUSICCUT_IMPORT_CACHE=str(self.root/'extracted'))):
            p.start();self.addCleanup(p.stop)
        storage.set_root(self.root/'music')
        folder=storage.root()/'Downloads'
        folder.mkdir()
        self.f1=make_wave(folder/'one.wav')
        self.f2=make_wave(folder/'two.wav')
        self.a=App(persist=True)
        self.a.attributes('-alpha',0.0)
        self.a.update()
        self.p=self.a.open_player()
        self.w=self.p.window
        self.w.attributes('-alpha',0.0)
        self.exceptions=[]
        self.a.report_callback_exception=lambda kind,value,tb:self.exceptions.append(value)
        self.a.update()

    def tearDown(self):
        self.a.destroy()
        del self.a,self.p,self.w
        gc.collect()
        self.assertFalse(self.exceptions)

    def until(self,condition,timeout=15):
        start=time.monotonic()
        while not condition() and time.monotonic()-start<timeout:
            self.a.update()
            time.sleep(.01)
        self.a.update()
        self.assertTrue(condition(),self.p.message)

    def test_real_native_drop_and_cover(self):
        if os.name!='nt':self.skipTest('Windows only')
        import ctypes as ct
        import struct
        self.assertTrue(self.w.drop.enabled)
        # Exercise WM_DROPFILES on this test player's own client window only.
        kernel=ct.WinDLL('kernel32')
        user=ct.WinDLL('user32')
        kernel.GlobalAlloc.restype=ct.c_void_p
        kernel.GlobalLock.restype=ct.c_void_p
        def drop(paths):
            data=struct.pack('<IiiII',20,0,0,0,1)+('\0'.join(map(str,paths))+'\0\0').encode('utf-16-le')
            handle=ct.c_void_p(kernel.GlobalAlloc(0x42,len(data)))
            ct.memmove(kernel.GlobalLock(handle),data,len(data))
            kernel.GlobalUnlock(handle)
            user.SendMessageW(ct.c_void_p(self.w.winfo_id()),0x233,handle,0)
        drop([self.f1,self.f2])
        self.until(lambda:len(self.p.tracks)==2)
        self.assertFalse(self.a.clips)
        image=self.root/'cover.png'
        Image.new('RGB',(200,190),'blue').save(image)
        drop([image])
        self.until(lambda:self.w.cover_image is not None)
        self.assertTrue(self.w.save_btn.instate(['!disabled']))
        dest=self.root/'result.wav'
        with patch('player_view.filedialog.asksaveasfilename',return_value=str(dest)):self.w.save_btn.invoke()
        self.until(lambda:not self.p.file_job)
        self.assertIsNotNone(art.embedded(dest))
        self.assertIsNone(art.embedded(self.f1))

    def test_library_add_play_delete_confirm_and_protect_timeline(self):
        self.w.library_btn.invoke()
        self.until(lambda:self.w.scan is None)
        self.w.search.set('two')
        keys=self.w.library.get_children()
        self.assertEqual(len(keys),1)
        self.w.play_download(keys[0])
        self.until(lambda:self.p.proc is not None)
        self.assertEqual(self.p.current.path,str(self.f2))
        self.w.library_btn.invoke()
        self.until(lambda:self.w.scan is None)
        self.w.search.set('')
        self.w.select_all_downloads()
        self.w.add_btn.invoke()
        self.until(lambda:not self.p.loading)
        self.assertEqual(len(self.p.tracks),2)
        self.w.library_btn.invoke()
        self.until(lambda:self.w.scan is None)
        self.w.select_all_downloads()
        with patch('player_library.recycle') as action:
            with patch('player_view.messagebox.askyesno',return_value=False):self.w.trash()
            action.assert_not_called()
            self.a.clips=[self.p.current]
            with patch('player_view.messagebox.askyesno',return_value=True):self.w.trash()
            action.assert_not_called()
            self.a.clips=[]
            action.side_effect=lambda path:path.rename(self.root/path.name)
            with patch('player_view.messagebox.askyesno',return_value=True):self.w.trash()
            self.until(lambda:not self.p.file_job and not self.w.scan)
            self.assertEqual(action.call_count,2)
        self.assertFalse(self.p.tracks)
        self.assertFalse(self.w.library.get_children())
        self.assertFalse(self.p.proc)

    def test_mixed_audio_zip_reorder_and_player_reopen(self):
        z=self.root/'tracks.zip'
        with zipfile.ZipFile(z,'w') as out:out.write(self.f2,'inside.wav')
        self.w.dropped([self.f1,z,self.f2,self.f1])
        self.until(lambda:not self.p.loading)
        self.assertEqual([c.name for c in self.p.tracks],['one.wav','inside.wav','two.wav'])
        self.p.play(0)
        tree=self.w.tree
        def row(key):
            x,y,w,h=tree.bbox(key)
            return SimpleNamespace(x=x+5,y=y+h//2,state=0)
        self.w.press_row(row('0'))
        self.w.move_row(row('2'))
        self.w.drop_row(row('2'))
        self.assertEqual(self.p.index(),2)
        self.assertIs(self.p.proc.order[2],self.p.current)
        self.p.hide()
        self.assertFalse(self.w.drop.enabled)
        self.p.show()
        self.p.window.attributes('-alpha',0.0)
        self.a.update()
        self.assertTrue(self.p.window.drop.enabled)
        self.p.remove([0,1,2])
        self.assertTrue(self.f1.is_file() and self.f2.is_file() and z.is_file())

    def test_resize_queue_search_and_drag_from_editor(self):
        c=probe(self.a.bin,self.f1)
        c.start=57
        c.title='Тривала назва '*80
        self.a.sel=0
        self.a.clips=[c,probe(self.a.bin,self.f2)]
        self.a.refresh();self.a.update()
        x,y,_,h=self.a.tree.bbox('0')
        start=SimpleNamespace(x=x+7,y=y+h//2)
        drop=SimpleNamespace(x=400,y=y+h//2+100,x_root=100,y_root=100)
        with patch.object(self.a,'winfo_containing',return_value=self.w.tree):
            self.a.row_press(start);self.a.row_motion(drop);self.a.row_release(drop)
        self.assertEqual(self.p.current.start,57)
        self.assertIs(self.a.clips[0],c)
        self.assertFalse(self.a.undo_stack)
        # Zoom the 100 ms fixtures far enough to drag a body, clear of trim handles.
        self.a.scale=1000
        self.a.draw()
        start_x,end_x=self.a.segments()[1][1:]
        mid=SimpleNamespace(x=(start_x+end_x)/2,y=80)
        with patch.object(self.a,'winfo_containing',return_value=self.w.tree):
            self.a.press(mid);self.a.move(drop);self.a.release(drop)
        self.assertEqual([c.name for c in self.p.tracks],['one.wav','two.wav'])
        self.assertEqual(self.a.sel,0)
        self.p.play()
        for i in range(42):
            self.w.geometry(f'{600+(i*47)%802}x{515+(i*71)%320}')
            self.a.update()
            self.w.poll()
        self.w.geometry('600x515');self.a.update();self.w.poll()
        for btn in (self.w.change_btn,self.w.save_btn,self.w.more_btn,self.w.library_btn):
            self.assertTrue(btn.winfo_ismapped())
            self.assertGreaterEqual(btn.winfo_width(),btn.winfo_reqwidth()-2)
        self.assertLessEqual(len(self.w.song.cget('text')),300)
        self.assertTrue(self.p.proc)
        self.p.checkpoint_at=0
        self.p.proc.position=(self.p.current,.03)
        self.p.tick()
        self.assertAlmostEqual(Player(self.a).offset,.03,places=3)
        self.assertEqual(len(self.w.seek.find_all()),3)

    def test_custom_picture_for_selected_downloads(self):
        self.a.import_link()
        d=self.a.link_window
        d.tracks=[net.Track('First'),net.Track('Second'),net.Track('Third',chosen=False)]
        d.current_track=d.tracks[0]
        image=self.root/'select.png'
        Image.new('RGB',(150,150),'green').save(image)
        with patch('link_dialog.filedialog.askopenfilename',return_value=str(image)):d.choose_picture(True)
        self.until(lambda:not d.picture_job)
        self.assertTrue(d.tracks[0].custom_picture)
        self.assertEqual(d.tracks[0].custom_picture,d.tracks[1].custom_picture)
        self.assertFalse(d.tracks[2].custom_picture)
        d.reset_picture()
        self.assertFalse(d.tracks[0].custom_picture)
        d.close()

if __name__=='__main__':unittest.main(verbosity=2)
