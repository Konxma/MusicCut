"""Playback-controller, mouse reorder and undo/redo regression tests."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from musiccut import App
from test_ui import clip


from playback import decode_command

class DummySession:
    def __init__(self,folder,clips,offset,fade_ms=8):
        self.folder=folder
        self.order=clips
        self.position=(clips[0],offset)
        self.returncode=self.error=None
    @property
    def args(self):
        return decode_command(self.folder,*self.position)
    def terminate(self):self.returncode=0
    def advance(self):
        i=self.order.index(self.position[0])+1
        if i<len(self.order):self.position=(self.order[i],0)
        else:self.returncode=0


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.a=App();self.a.geometry('1100x740');self.a.update();self.a.clips=[clip('One.wav',30),clip('Two.wav',60),clip('Three.wav',45)];self.a.sel=0;self.a.refresh();self.a.fit();self.a.update()
        self.patcher=patch('musiccut.Session',DummySession);self.patcher.start()
    def tearDown(self):self.a.destroy();self.patcher.stop()
    def canvas_event(self,i,frac,y=20):
        _,start,end=self.a.segments()[i];return SimpleNamespace(x=start+(end-start)*frac-self.a.cv.canvasx(0),y=y)
    def value(self,proc,key):return float(proc.args[proc.args.index(key)+1])
    def test_click_seek_from_stopped_and_start_timeline(self):
        a=self.a;a.clips[1].start=10*44100;a.fit();a.update();a.press(self.canvas_event(1,.4));a.release(None)
        self.assertEqual(a.sel,1);self.assertAlmostEqual(a.cursor[1],20,delta=1/a.scale);self.assertTrue(a.cv.find_withtag('playhead'));offset=a.cursor[1]
        a.play_timeline();self.assertEqual(a.proc.position[0].path,'Two.wav');self.assertAlmostEqual(self.value(a.proc,'-ss'),10+offset,places=7);self.assertAlmostEqual(self.value(a.proc,'-t'),50-offset,places=7);self.assertEqual([c.name for c in a.queue],['Three.wav'])
    def test_scrub_during_play_and_resume(self):
        a=self.a;a.play_timeline();old=a.proc;a.press(self.canvas_event(0,.5));self.assertEqual(old.returncode,0);self.assertIsNone(a.proc)
        a.move(self.canvas_event(1,.25));self.assertAlmostEqual(a.cursor[1],15,delta=1/a.scale);offset=a.cursor[1];a.release(None)
        self.assertEqual(a.proc.position[0].path,'Two.wav');self.assertAlmostEqual(self.value(a.proc,'-ss'),offset,places=7);self.assertAlmostEqual(self.value(a.proc,'-t'),60-offset,places=7);self.assertEqual([c.name for c in a.queue],['Three.wav'])
    def test_reorder_while_playing_keeps_audio_and_updates_queue(self):
        a=self.a;a.set_cursor(a.clips[1],12);a.play_timeline();proc=a.proc;playing=a.playing[0]
        self.assertTrue(a.move_clip(1,0));self.assertIs(a.proc,proc);self.assertIs(a.playing[0],playing);self.assertEqual([c.name for c in a.clips],['Two.wav','One.wav','Three.wav']);self.assertEqual([c.name for c in a.queue],['One.wav','Three.wav'])
        a.proc.advance();a.after_cancel(a._tick_job);a.tick();self.assertEqual(a.proc.position[0].path,'One.wav')
    def test_drag_rows_and_undo_redo(self):
        a=self.a;a.update();a.tree.see('0');a.update_idletasks();b0=a.tree.bbox('0');b2=a.tree.bbox('2')
        self.assertTrue(b0 and b2);a.row_press(SimpleNamespace(x=b0[0]+8,y=b0[1]+b0[3]//2));a.row_motion(SimpleNamespace(x=b2[0]+8,y=b2[1]+b2[3]//2));a.row_release()
        self.assertEqual([c.name for c in a.clips],['Two.wav','Three.wav','One.wav']);self.assertEqual(len(a.undo_stack),1);a.undo();self.assertEqual([c.name for c in a.clips],['One.wav','Two.wav','Three.wav']);a.redo();self.assertEqual([c.name for c in a.clips],['Two.wav','Three.wav','One.wav'])
        self.assertTrue(a.bind('<Control-z>'));self.assertTrue(a.bind('<Control-y>'))
    def test_undo_trim_remove_and_import(self):
        a=self.a;a.start.set('00:04.000');a.end.set('00:15.000');a.bounds();self.assertAlmostEqual(a.clips[0].length,11);a.undo();self.assertEqual(a.clips[0].length,30);a.redo();self.assertEqual(a.clips[0].start,4*44100)
        a.remove();self.assertEqual(len(a.clips),2);a.undo();self.assertEqual(len(a.clips),3);a.finish_import([clip('Four.wav',20)],[],False);self.assertEqual(len(a.clips),4);a.undo();self.assertEqual(len(a.clips),3);a.redo();self.assertEqual(len(a.clips),4)
    def finish_current(self):
        a=self.a
        a.proc.advance()
        a.after_cancel(a._tick_job)
        a.tick()
    def test_space_continues_after_seek_to_end_of_playlist(self):
        a=self.a
        a.set_cursor(a.clips[0],29)
        a.clips[1].start=44100*4
        a.space(None)
        self.finish_current()
        self.assertEqual(a.sel,1)
        self.assertEqual(a.proc.position[0].path,'Two.wav')
        self.assertEqual(self.value(a.proc,'-ss'),4)
        self.finish_current()
        self.assertEqual(a.proc.position[0].path,'Three.wav')
        self.finish_current()
        self.assertIsNone(a.proc)
    def test_selected_plays_remaining_even_when_cursor_elsewhere(self):
        a=self.a
        a.set_cursor(a.clips[2],20)
        a.select(1)
        a.listen_btn.invoke()
        self.assertEqual(a.proc.position[0].path,'Two.wav')
        self.assertNotIn('-ss',a.proc.args)
        self.finish_current()
        self.assertEqual(a.proc.position[0].path,'Three.wav')
    def test_preview_does_not_trap_space_in_single_mode(self):
        a=self.a
        a.preview_single()
        self.finish_current()
        self.assertIsNone(a.proc)
        a.set_cursor(a.clips[0],5)
        a.space(None)
        self.finish_current()
        self.assertEqual(a.proc.position[0].path,'Two.wav')
    def test_drag_undo_redo(self):
        a=self.a
        for edge,target in [(1,.62),(0,.1)]:
            a.press(self.canvas_event(0,edge,80))
            a.move(self.canvas_event(0,target,80))
            a.release(None)
            shortened=a.clips[0].length
            self.assertLess(shortened,30)
            self.assertEqual(len(a.undo_stack),1)
            a.history_key(SimpleNamespace(keycode=90,state=4))
            self.assertEqual(a.clips[0].length,30)
            a.redo()
            self.assertEqual(a.clips[0].length,shortened)
            a.undo()
    def test_undo_while_dragging(self):
        a=self.a
        a.press(self.canvas_event(0,1,80))
        a.move(self.canvas_event(0,.65,80))
        a.undo()
        a.release(None)
        self.assertEqual(a.clips[0].length,30)
        self.assertFalse(a.undo_stack)
    def test_restore_milliseconds(self):
        a=self.a
        c=a.clips[0]
        c.rate=48000
        c.samples=c.end=32*c.rate+7
        a.refresh()
        with patch('musiccut.messagebox.showerror') as error:
            for text,expected in [('00:31',1488000),('00:31 , 125',1494000),('00:32 .000',c.samples),('31.999',1535952),('32',c.samples)]:
                a.end.set(text)
                a.bounds()
                self.assertEqual(c.end,expected)
            error.assert_not_called()
            a.undo()
            self.assertEqual(a.end.get(),'00:31.999')
            a.redo()
            self.assertEqual(a.clips[0].end,c.samples)
            a.end.set('32..000')
            a.bounds()
            error.assert_called_once()
            self.assertNotIn('float',str(error.call_args))
    def test_seek_arrows_and_stop_cursor(self):
        a=self.a;a.set_cursor(a.clips[0],28);a.skip(5);self.assertEqual(a.sel,1);self.assertAlmostEqual(a.cursor[1],3,places=4);a.skip(-5);self.assertEqual(a.sel,0);self.assertAlmostEqual(a.cursor[1],28,places=4)
        a.play_timeline();a.stop();self.assertIsNotNone(a.cursor);self.assertTrue(a.cv.find_withtag('playhead'))

class StreamTests(unittest.TestCase):
    def test_pcm_join(self):
        import array, tempfile, wave, playback
        from engine import find_tools, probe, Path
        from collections import deque
        chunks=[]
        class Capture:
            def __init__(self):self.pending=deque()
            def reap(self):pass
            def write(self,data,c,pos):chunks.append(data)
            def close(self):pass
        with tempfile.TemporaryDirectory() as folder:
            clips=[]
            for i,value in enumerate([8192,16384,8192]):
                path=str(Path(folder)/f'{i}.wav')
                with wave.open(path,'wb') as f:
                    f.setparams((2,2,48000,0,'NONE','NONE'))
                    f.writeframes(array.array('h',[value]*9600).tobytes())
                clips.append(probe(find_tools(),path))
            session=playback.Session(find_tools(),clips,0,Capture)
            session.thread.join(15)
            if session.thread.is_alive():session.terminate();self.fail('Playback timed out')
            self.assertEqual(session.returncode,0,session.error)
            self.assertFalse(session.children)
            pcm=array.array('f',b''.join(chunks))[::2]
            self.assertEqual(len(pcm),14400-2*playback.BLEND)
            self.assertGreaterEqual(min(pcm),.2499)
            self.assertAlmostEqual(max(pcm),.5,places=5)
            self.assertLess(max(abs(a-b) for a,b in zip(pcm,pcm[1:])),.002)

            for ms,frames in [(0,14400),(25,12000),(500,9600)]:
                chunks.clear()
                session=playback.Session(find_tools(),clips,0,Capture,fade_ms=ms)
                session.thread.join(15)
                self.assertEqual(session.returncode,0,session.error)
                self.assertEqual(sum(map(len,chunks))//8,frames)

if __name__=='__main__':unittest.main(verbosity=2)
