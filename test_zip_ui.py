import ctypes
from ctypes import wintypes
import os
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from musiccut import App
from test_zip_import import wav_bytes


class ZipUITests(unittest.TestCase):
    def test_native_drop_preview_manual_order_and_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'Тестові треки.zip'
            with zipfile.ZipFile(path,'w') as z:
                z.writestr('album/10 - Ten.wav',wav_bytes(10));z.writestr('album/2 - Two.wav',wav_bytes(2));z.writestr('album/1 - One.wav',wav_bytes(1))
            original=path.read_bytes();old=os.environ.get('MUSICCUT_IMPORT_CACHE');os.environ['MUSICCUT_IMPORT_CACHE']=str(root/'imported')
            app=App();app.update();app.update_idletasks()
            try:
                self.assertTrue(app.drop.enabled)
                # Deliver a genuine Win32 DROPFILES payload to the timeline HWND.
                k=ctypes.WinDLL('kernel32');u=ctypes.WinDLL('user32');ptr=ctypes.c_void_p
                k.GlobalAlloc.argtypes=[wintypes.UINT,ctypes.c_size_t];k.GlobalAlloc.restype=ptr;k.GlobalLock.argtypes=[ptr];k.GlobalLock.restype=ptr;k.GlobalUnlock.argtypes=[ptr];k.GlobalUnlock.restype=wintypes.BOOL
                u.SendMessageW.argtypes=[wintypes.HWND,wintypes.UINT,ctypes.c_size_t,ctypes.c_ssize_t];u.SendMessageW.restype=ctypes.c_ssize_t
                payload=struct.pack('<IiiII',20,0,0,0,1)+(str(path)+'\0\0').encode('utf-16-le');handle=k.GlobalAlloc(0x42,len(payload));self.assertTrue(handle);mem=k.GlobalLock(handle);ctypes.memmove(mem,payload,len(payload));k.GlobalUnlock(handle)
                u.SendMessageW(app.cv.winfo_id(),0x233,handle,0);app.update();app.update_idletasks()
                dialog=app.sort_dialog;self.assertIsNotNone(dialog);self.assertEqual([i.number for i in dialog.items],[1,2,10]);self.assertFalse((root/'imported').exists())
                for size in ['820x600','660x460']:
                    dialog.geometry(size);app.update();app.update_idletasks()
                    self.assertTrue(dialog.confirm_button.winfo_ismapped());self.assertLessEqual(dialog.confirm_button.winfo_rooty()+dialog.confirm_button.winfo_height(),dialog.winfo_rooty()+dialog.winfo_height())
                dialog.sort_by(True);self.assertEqual([i.number for i in dialog.items],[10,2,1]);dialog.tree.selection_set('2');dialog.select_changed();dialog.pos.set('2');dialog.move_to();self.assertEqual([i.number for i in dialog.items],[10,1,2]);dialog.confirm()
                def poll():
                    if not app.busy:app.quit()
                    else:app.after(30,poll)
                app.after(30,poll);app.after(20000,app.quit);app.mainloop();self.assertFalse(app.busy)
                self.assertEqual([i.name for i in app.clips],['10 - Ten.wav','1 - One.wav','2 - Two.wav']);self.assertEqual(path.read_bytes(),original)
                self.assertTrue(all(Path(c.path).is_relative_to(root/'imported') for c in app.clips))
            finally:
                app.destroy()
                if old is None:os.environ.pop('MUSICCUT_IMPORT_CACHE',None)
                else:os.environ['MUSICCUT_IMPORT_CACHE']=old

if __name__=='__main__':unittest.main(verbosity=2)
