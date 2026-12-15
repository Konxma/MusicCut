"""Native Tk smoke tests: empty controls, selection, trimming and window bounds."""
from pathlib import Path
from types import SimpleNamespace
import unittest
from musiccut import App
from engine import Clip

def clip(name,duration):
    rate=44100
    return Clip(name,duration*rate,rate,2,'stereo','pcm_s16le','s16',16,0,duration*rate,[.25,.3,.5,.6]*120)

class UITests(unittest.TestCase):
    def setUp(self):
        self.app=App();self.app.geometry('960x720');self.app.update();self.app.update_idletasks()
    def tearDown(self):self.app.destroy()
    def test_cancel_save_and_reopen(self):
        from unittest.mock import patch
        import tkinter as tk
        from tkinter import ttk
        a=self.app
        a.clips=[clip('demo.mp3',100)]
        a.clips[0].codec='mp3'
        a.sel=0
        a.refresh()
        def walk(w):
            for child in w.winfo_children():
                yield child
                yield from walk(child)
        with patch('musiccut.filedialog.asksaveasfilename',return_value=''):
            for _ in range(2):
                a.export_dialog(False)
                win=a.grab_current()
                self.assertIsInstance(win,tk.Toplevel)
                next(w for w in walk(win) if isinstance(w,ttk.Button) and w['text']=='Export').invoke()
                a.update()
                self.assertIsNone(a.grab_current())
                self.assertFalse(a.busy)
    def test_quit_during_export(self):
        from unittest.mock import patch
        a=self.app
        a.busy=a.exporting=True
        a.close()
        self.assertTrue(a.winfo_exists())
        with patch.object(a,'destroy') as destroy:
            a.finish_export(['mix.mp3'],[])
            destroy.assert_called_once()
    def test_zoom_bar(self):
        a=self.app
        a.clips=[clip('test.wav',900)]
        a.sel=0
        a.refresh()
        a.set_cursor(a.clips[0],60)
        a.update()
        for widget in [a.zoom_bar,*a.zoom_bar.winfo_children()[:3]]:
            before=a.scale
            widget.event_generate('<MouseWheel>',delta=120)
            a.update()
            self.assertAlmostEqual(a.scale,before*1.25)
            self.assertAlmostEqual(a.z.get(),a.scale)
            self.assertAlmostEqual(20+60*a.scale-a.cv.canvasx(0),320,delta=2)
            widget.event_generate('<MouseWheel>',delta=-120)
            a.update()
            self.assertAlmostEqual(a.scale,before)
        self.assertEqual(a.cursor[1],60)
    def test_empty_and_minimum_size(self):
        a=self.app
        self.assertTrue(a.export_all_btn.instate(['disabled']));self.assertTrue(a.e1.instate(['disabled']));self.assertFalse(a.add.instate(['disabled']))
        for widget in [a.export_clip_btn,a.remove_btn,a.add,a.e1]:
            self.assertTrue(widget.winfo_ismapped());self.assertLessEqual(widget.winfo_rooty()+widget.winfo_height(),a.winfo_rooty()+a.winfo_height())
    def test_selected_handles_at_seam(self):
        a=self.app;a.clips=[clip('One.wav',30),clip('Two.wav',30)];a.sel=1;a.refresh();a.fit();a.update()
        _,x,_=a.segments()[1];a.press(SimpleNamespace(x=x-a.cv.canvasx(0),y=60));self.assertEqual(a.drag[:2],(1,'start'))
        a.move(SimpleNamespace(x=x-a.cv.canvasx(0)+10));a.release(None);self.assertGreater(a.clips[1].start,0);self.assertEqual(a.clips[0].start,0)
        a.start.set('00:03.000');a.end.set('00:15.000');a.bounds();self.assertEqual(a.clips[1].start,3*44100);self.assertEqual(a.clips[1].end,15*44100)
        a.reorder(-1);self.assertEqual(a.clips[0].name,'Two.wav');a.reset();self.assertEqual(a.clips[0].start,0);self.assertEqual(a.clips[0].end,30*44100)
        a.remove();self.assertEqual(len(a.clips),1)
    def test_long_title_and_enabled_states(self):
        a=self.app;a.clips=[clip('Дуже довга назва музичного файлу ' * 8+'.wav',120)];a.sel=0;a.refresh();a.update();a.draw();a.update_idletasks()
        self.assertTrue('…' in a.clip_name.get());self.assertFalse(a.export_clip_btn.instate(['disabled']));self.assertTrue(a.up_btn.instate(['disabled']))
        self.assertLessEqual(a.name_label.winfo_width(),a.name_label.master.winfo_width())

if __name__=='__main__':unittest.main(verbosity=2)
