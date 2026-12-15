"""Playback-controller, mouse reorder and undo/redo regression tests."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from musiccut import App
from test_ui import clip


class DummyProcess:
    def __init__(self,args):self.args=args;self.returncode=None
    def poll(self):return self.returncode
    def terminate(self):self.returncode=0
    def wait(self,timeout=None):return self.returncode
    def kill(self):self.returncode=0


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.a=App();self.a.geometry('1100x740');self.a.update();self.a.clips=[clip('One.wav',30),clip('Two.wav',60),clip('Three.wav',45)];self.a.sel=0;self.a.refresh();self.a.fit();self.a.update()
        self.procs=[];self.patcher=patch('musiccut.subprocess.Popen',side_effect=self.launch);self.patcher.start()
    def launch(self,args,**kw):
        proc=DummyProcess(args);self.procs.append(proc);return proc
    def tearDown(self):self.a.destroy();self.patcher.stop()
    def canvas_event(self,i,frac,y=20):
        _,start,end=self.a.segments()[i];return SimpleNamespace(x=start+(end-start)*frac-self.a.cv.canvasx(0),y=y)
    def value(self,proc,key):return float(proc.args[proc.args.index(key)+1])
    def test_click_seek_from_stopped_and_start_timeline(self):
        a=self.a;a.clips[1].start=10*44100;a.fit();a.update();a.press(self.canvas_event(1,.4));a.release(None)
        self.assertEqual(a.sel,1);self.assertAlmostEqual(a.cursor[1],20,delta=1/a.scale);self.assertTrue(a.cv.find_withtag('playhead'));offset=a.cursor[1]
        a.play_timeline();self.assertEqual(a.proc.args[-1],'Two.wav');self.assertAlmostEqual(self.value(a.proc,'-ss'),10+offset,places=7);self.assertAlmostEqual(self.value(a.proc,'-t'),50-offset,places=7);self.assertEqual([c.name for c in a.queue],['Three.wav'])
    def test_scrub_during_play_and_resume(self):
        a=self.a;a.play_timeline();old=a.proc;a.press(self.canvas_event(0,.5));self.assertEqual(old.returncode,0);self.assertIsNone(a.proc)
        a.move(self.canvas_event(1,.25));self.assertAlmostEqual(a.cursor[1],15,delta=1/a.scale);offset=a.cursor[1];a.release(None)
        self.assertEqual(a.proc.args[-1],'Two.wav');self.assertAlmostEqual(self.value(a.proc,'-ss'),offset,places=7);self.assertAlmostEqual(self.value(a.proc,'-t'),60-offset,places=7);self.assertEqual([c.name for c in a.queue],['Three.wav'])
    def test_reorder_while_playing_keeps_audio_and_updates_queue(self):
        a=self.a;a.set_cursor(a.clips[1],12);a.play_timeline();proc=a.proc;playing=a.playing[0]
        self.assertTrue(a.move_clip(1,0));self.assertIs(a.proc,proc);self.assertIs(a.playing[0],playing);self.assertEqual([c.name for c in a.clips],['Two.wav','One.wav','Three.wav']);self.assertEqual([c.name for c in a.queue],['One.wav','Three.wav'])
        a.proc.returncode=0;a.after_cancel(a._tick_job);a.tick();self.assertEqual(a.proc.args[-1],'One.wav')
    def test_drag_rows_and_undo_redo(self):
        a=self.a;a.update();a.tree.see('0');a.update_idletasks();b0=a.tree.bbox('0');b2=a.tree.bbox('2')
        self.assertTrue(b0 and b2);a.row_press(SimpleNamespace(x=b0[0]+8,y=b0[1]+b0[3]//2));a.row_motion(SimpleNamespace(x=b2[0]+8,y=b2[1]+b2[3]//2));a.row_release()
        self.assertEqual([c.name for c in a.clips],['Two.wav','Three.wav','One.wav']);self.assertEqual(len(a.undo_stack),1);a.undo();self.assertEqual([c.name for c in a.clips],['One.wav','Two.wav','Three.wav']);a.redo();self.assertEqual([c.name for c in a.clips],['Two.wav','Three.wav','One.wav'])
        self.assertTrue(a.bind('<Control-z>'));self.assertTrue(a.bind('<Control-y>'))
    def test_undo_trim_remove_and_import(self):
        a=self.a;a.start.set('00:04.000');a.end.set('00:15.000');a.bounds();self.assertAlmostEqual(a.clips[0].length,11);a.undo();self.assertEqual(a.clips[0].length,30);a.redo();self.assertEqual(a.clips[0].start,4*44100)
        a.remove();self.assertEqual(len(a.clips),2);a.undo();self.assertEqual(len(a.clips),3);a.finish_import([clip('Four.wav',20)],[],False);self.assertEqual(len(a.clips),4);a.undo();self.assertEqual(len(a.clips),3);a.redo();self.assertEqual(len(a.clips),4)
    def test_seek_arrows_and_stop_cursor(self):
        a=self.a;a.set_cursor(a.clips[0],28);a.skip(5);self.assertEqual(a.sel,1);self.assertAlmostEqual(a.cursor[1],3,places=4);a.skip(-5);self.assertEqual(a.sel,0);self.assertAlmostEqual(a.cursor[1],28,places=4)
        a.play_timeline();a.stop();self.assertIsNotNone(a.cursor);self.assertTrue(a.cv.find_withtag('playhead'))

if __name__=='__main__':unittest.main(verbosity=2)
