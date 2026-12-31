"""Regression tests for the independent listening queue and hover shortcuts."""
import array
import gc
from collections import deque
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import wave

from PIL import Image
from engine import find_tools, probe
import link_engine as net
from musiccut import App
import playback
import player
import player_view
import preferences
from test_ui import clip
import ui


def make_wave(path):
    with wave.open(str(path),'wb') as f:
        f.setparams((2,2,48000,0,'NONE','NONE'))
        f.writeframes(array.array('h',[8192]*9600).tobytes())
    return path


class StubSession:
    def __init__(self,folder,tracks,offset,index,volume,repeat,fade_ms):
        self.order=tuple(tracks)
        self.position=(tracks[index],offset)
        self.volume=volume
        self.repeat=repeat
        self.error=self.failed_clip=self.returncode=None
    def terminate(self):self.returncode=0


class PlayerTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for setting in (patch.object(preferences,'path',self.root/'options.json'),
                        patch.object(net,'ROOT',self.root),
                        patch.dict(os.environ,MUSICCUT_IMPORT_CACHE=str(self.root/'extracted')),
                        patch('player.Session',StubSession)):
            setting.start()
            self.addCleanup(setting.stop)
        self.app=App(persist=True)
        self.app.geometry('960x720')
        self.app.clips=[clip(str(self.root/'one.wav'),30),clip(str(self.root/'two.mp3'),25)]
        self.app.clips[0].start=44100*5
        self.app.clips[0].title='First'
        self.app.clips[0].source_url='https://soundcloud.com/example/test'
        self.app.sel=0
        self.app.refresh()
        self.app.update()

    def tearDown(self):
        self.app.destroy()
        # Finalize this test's Tk interpreter on its owner thread, before the
        # next test starts a decoder or cover reader in another thread.
        del self.app
        gc.collect()

    def wait_for_tracks(self):
        def poll():
            if self.app.player.loading:self.app.after(30,poll)
            else:self.app.quit()
        self.app.after(30,poll)
        deadline=self.app.after(20000,self.app.quit)
        self.app.mainloop()
        self.app.after_cancel(deadline)
        self.assertIsNone(self.app.player.loading)
        self.app.update()

    def test_timeline_copy_edits_and_reopen(self):
        a=self.app
        a.enqueue_btn.invoke()
        p=a.player
        self.assertEqual(len(p.tracks),1)
        self.assertEqual(p.current.start,44100*5)
        p.window.timeline_btn.invoke()
        self.assertEqual(len(p.tracks),2)
        a.reset()
        self.assertEqual(p.current.length,25)
        a.to_player()
        self.assertEqual([c.length for c in p.tracks],[25,25,30])
        p.move(0,1)
        p.remove([2])
        self.assertEqual([c.length for c in a.clips],[30,25])
        a.undo()
        self.assertEqual([c.length for c in p.tracks],[25,25])
        p.play(1)
        p.proc.position=(p.current,12.04)
        p.set_volume(33)
        p.cycle_repeat()
        p.close()
        saved=player.Player(a)
        self.assertEqual(saved.index(),1)
        self.assertEqual(saved.offset,12.04)
        self.assertIsNone(saved.proc)
        self.assertEqual((saved.volume,saved.repeat),(33,'all'))
        self.assertEqual(saved.current.source_url,'https://soundcloud.com/example/test')
        self.assertEqual(saved.current.start,5*44100)

    def test_play_pause_seek_volume_and_transition(self):
        a=self.app
        a.to_player(True)
        p=a.player
        w=p.window
        w.play.invoke()
        self.assertEqual(p.proc.volume,.8)
        p.proc.position=(p.current,10.25)
        w.play.invoke()
        self.assertIsNone(p.proc)
        self.assertEqual(p.offset,10.25)
        w.play.invoke()
        self.assertEqual(p.proc.position[1],10.25)
        w.seek_to(.5)
        self.assertEqual(p.proc.position[1],12.5)
        w.volume.command(.37)
        w.mute.invoke()
        self.assertEqual(p.proc.volume,0)
        w.mute.invoke()
        self.assertEqual(p.proc.volume,.37)
        w.repeat.invoke()
        self.assertEqual(p.proc.repeat,'all')
        w.repeat.invoke()
        self.assertEqual(p.proc.repeat,'one')
        w.next.invoke()
        self.assertEqual(p.index(),1)
        w.prev.invoke()
        self.assertEqual(p.index(),0)
        w.repeat.invoke()
        p.proc.position=(p.tracks[1],.4)
        p.tick()
        self.assertEqual(p.index(),1)
        self.assertEqual(w.tree.selection(),('1',))
        w.stop.invoke()
        self.assertEqual(p.offset,0)
        self.assertIsNone(p.proc)
        p.shuffle()
        self.assertEqual([c.name for c in a.clips],['one.wav','two.mp3'])
        self.assertEqual([c.name for c in p.tracks],['two.mp3','one.wav'])

    def test_no_double_playback_and_no_stale_callbacks(self):
        from test_transport import DummySession
        a=self.app
        a.to_player(True)
        p=a.player
        with patch('musiccut.Session',DummySession):
            a.play_timeline()
            p.play()
            self.assertIsNone(a.proc)
            p.hide()
            self.assertTrue(a.stop_btn.instate(['!disabled']))
            a.stop_btn.invoke()
            self.assertIsNone(p.proc)
            p.show()
            p.play(0)
            session=p.proc
            a.play_selected()
            self.assertEqual(session.returncode,0)
            self.assertIsNone(p.proc)
            p.play(0)
            p.proc.returncode=1
            p.proc.error='Unreadable file'
            p.proc.failed_clip=p.tracks[0]
            p.tick()
            self.assertEqual(p.index(),1)
            p.remove([0,1])
            self.assertIsNone(p.proc)
            self.assertIsNone(p.current)

    def test_local_files_and_cover(self):
        song=make_wave(self.root/'audio.wav')
        image=self.root/'art.jpg'
        Image.new('RGB',(160,140),'teal').save(image)
        net.embed_cover(song,image,net.Track('A song','An artist',album='Album'),1)
        self.assertEqual(player_view.read_cover(song).size,(112,112))
        p=self.app.open_player()
        p.add_files([self.root/'missing.wav',song])
        p.add_clips(self.app.clips[:1])
        self.wait_for_tracks()
        self.assertEqual(len(p.tracks),2)
        self.assertEqual((p.tracks[0].title,p.tracks[0].artist,p.tracks[0].album),('A song','An artist','Album'))
        self.assertTrue(song.exists())
        self.assertTrue(p.tracks[1].source_url)
        p.remove([0,1])
        self.assertTrue(song.exists())

    def test_history_selection_and_zip(self):
        a=self.app
        before=a.timeline_rows()
        urls=['https://soundcloud.com/example/one','https://soundcloud.com/example/two']
        tracks=[net.Track(name,'Artist',link=url) for name,url in zip(['One','Two'],urls)]
        source=make_wave(self.root/'source.wav')
        for target,dest in [('folder',self.root/'album'),('zip',self.root/'album.zip')]:
            batch=net.Batch(tracks,a.bin,'Original',target,dest,1,net.DEFAULT)
            with patch.object(net,'download',return_value=source):batch.run(lambda *args:None)
            batch.cleanup()
            a.download_history()
            a.update()
            h=a.link_window.history_dialog
            h.tree.selection_set(batch.uid)
            a.update()
            if target=='folder':h.tracks.selection_set('2')
            a.update()
            h.player_btn.invoke()
            self.assertIsNone(a.link_window)
            self.wait_for_tracks()
            self.assertEqual(a.timeline_rows(),before)
            self.assertTrue(source.is_file())
        self.assertEqual([c.title for c in a.player.tracks],['Two','One','Two'])
        self.assertEqual([c.source_url for c in a.player.tracks],[urls[1],*urls])

    def test_hover_space_and_text(self):
        a=self.app
        def send(focus,target):
            top=focus.winfo_toplevel()
            focus.focus_force()
            a.update()
            with patch.object(top,'winfo_containing',return_value=target):
                focus.event_generate('<KeyPress-space>')
                focus.event_generate('<KeyPress-space>')
                focus.event_generate('<KeyRelease-space>')
                a.update()
        send(a.play_btn,a.enqueue_btn)
        self.assertEqual(len(a.player.tracks),1)
        self.assertIsNone(a.proc)
        p=a.player
        w=p.window
        send(w.next,w.play)
        self.assertIsNotNone(p.proc)
        send(w.next,w.mute)
        self.assertEqual(p.volume,0)
        send(w.next,w.stop)
        self.assertIsNone(p.proc)
        p.hide()
        a.start.set('00:01')
        a.e1.icursor('end')
        send(a.e1,a.clear_btn)
        self.assertIn(' ',a.start.get())
        self.assertEqual(len(a.clips),2)

    def test_space_over_timeline_and_inactive_controls(self):
        from test_transport import DummySession
        a=self.app
        a.set_cursor(a.clips[0],5)
        with patch('musiccut.Session',DummySession):
            a.cv.hover_space(a.segments()[1][1]+20,80)
            self.assertIs(a.proc.position[0],a.clips[1])
            position=a.proc.position[1]
            self.assertGreater(position,0)
            a.cv.hover_space(20,90)
            self.assertIsNone(a.proc)
            a.cv.hover_space(a.segments()[1][1]+15,80)
            self.assertAlmostEqual(a.proc.position[1],position)
            a.to_player(True)
            a.player.play()
            a.player.hide()
            a.focus_force()
            a.update()
            a.space(None)
            self.assertIsNone(a.player.proc)
            a.space(None)
            self.assertIsNotNone(a.player.proc)
            self.assertIsNone(a.proc)

    def test_appearance_and_minimum_size(self):
        a=self.app
        old=preferences.theme,preferences.language
        try:
            a.to_player(True)
            a.player.play()
            for theme,language in [('dark','uk'),('light','uk'),('light','en'),('dark','en')]:
                a.appearance('theme',theme)
                a.appearance('language',language)
                w=a.player.window
                w.geometry('600x515')
                a.update()
                self.assertIsNotNone(a.player.proc)
                self.assertEqual(w.art.cget('bg'),ui.TIMELINE)
                self.assertEqual(w.play.cget('text'),'Пауза' if language=='uk' else 'Pause')
                for b in [w.play,w.prev,w.next,w.volume,w.repeat,w.shuffle,w.timeline_btn,w.clear,w.remove,
                          a.player_btn,a.enqueue_btn,a.settings_btn,a.open_btn,a.remove_btn]:
                    top=b.winfo_toplevel()
                    self.assertTrue(b.winfo_ismapped(),str(b))
                    self.assertGreaterEqual(b.winfo_width(),b.winfo_reqwidth()-2,str(b))
                    self.assertLessEqual(b.winfo_rootx()+b.winfo_width(),top.winfo_rootx()+top.winfo_width())
                self.assertGreater(w.tree.winfo_height(),66)
        finally:
            preferences.theme,preferences.language=old
            ui.palette()

    def test_invalid_queue_data(self):
        p=player.Player(self.app)
        p.path.write_text(json.dumps({'version':1,'volume':900,'repeat':'invalid',
            'tracks':[None,{},dict(path='http://localhost/audio.wav'),dict(path='file.exe')]}))
        saved=player.Player(self.app)
        self.assertFalse(saved.tracks)
        self.assertEqual((saved.repeat,saved.volume),('off',100))


class PlayerAudioTests(unittest.TestCase):
    def test_real_decode_volume_and_repeat(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            tools=find_tools()
            clips=[probe(tools,make_wave(root/f'{i}.wav')) for i in range(3)]
            chunks=[]
            class Sink:
                def __init__(self):self.pending=deque()
                def reap(self):pass
                def write(self,data,c,pos):chunks.append((c,data))
                def close(self):pass
            s=playback.Session(tools,clips,0,Sink,index=1,volume=.5,fade_ms=0)
            s.thread.join(15)
            if s.thread.is_alive():s.terminate();self.fail('Audio test timed out')
            self.assertEqual(s.returncode,0,s.error)
            self.assertIs(chunks[0][0],clips[1])
            self.assertIs(chunks[-1][0],clips[2])
            samples=array.array('f',b''.join(data for _,data in chunks))
            self.assertAlmostEqual(max(samples),.125,places=5)
            self.assertFalse(s.children)
            s.repeat='one'
            self.assertIs(s.following(clips[-1]),clips[-1])
            s.repeat='all'
            self.assertIs(s.following(clips[-1]),clips[0])
            self.assertEqual(playback.gain(samples.tobytes(),0,0),bytes(len(samples)*4))
            ramp=array.array('f',playback.gain(samples.tobytes(),1,0))
            self.assertLess(max(abs(a-b) for a,b in zip(ramp,ramp[1:])),.001)
            self.assertEqual(ramp[-1],0)

if __name__=='__main__':unittest.main(verbosity=2)
