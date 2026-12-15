"""Native Windows Shell file drops, without external Tk drag-and-drop libraries."""
import ctypes
from ctypes import wintypes
import sys

WM_DROPFILES=0x0233
DROP_COUNT=0xffffffff


class WindowsDrop:
    def __init__(self,root,on_paths):
        self.root=root;self.on_paths=on_paths;self.handles=[];self.enabled=False
        if sys.platform!='win32':return
        self.shell=ctypes.WinDLL('shell32',use_last_error=True);self.comctl=ctypes.WinDLL('comctl32',use_last_error=True);self.user=ctypes.WinDLL('user32',use_last_error=True)
        intptr=ctypes.c_ssize_t;uintptr=ctypes.c_size_t
        self.callback_type=ctypes.WINFUNCTYPE(intptr,wintypes.HWND,wintypes.UINT,uintptr,intptr,uintptr,uintptr)
        self.callback=self.callback_type(self.window_proc)
        self.comctl.SetWindowSubclass.argtypes=[wintypes.HWND,self.callback_type,uintptr,uintptr];self.comctl.SetWindowSubclass.restype=wintypes.BOOL
        self.comctl.RemoveWindowSubclass.argtypes=[wintypes.HWND,self.callback_type,uintptr];self.comctl.RemoveWindowSubclass.restype=wintypes.BOOL
        self.comctl.DefSubclassProc.argtypes=[wintypes.HWND,wintypes.UINT,uintptr,intptr];self.comctl.DefSubclassProc.restype=intptr
        self.shell.DragAcceptFiles.argtypes=[wintypes.HWND,wintypes.BOOL];self.shell.DragAcceptFiles.restype=None
        self.shell.DragQueryFileW.argtypes=[wintypes.HANDLE,wintypes.UINT,wintypes.LPWSTR,wintypes.UINT];self.shell.DragQueryFileW.restype=wintypes.UINT
        self.shell.DragFinish.argtypes=[wintypes.HANDLE];self.shell.DragFinish.restype=None
        self.user.GetParent.argtypes=[wintypes.HWND];self.user.GetParent.restype=wintypes.HWND
        self.user.IsWindow.argtypes=[wintypes.HWND];self.user.IsWindow.restype=wintypes.BOOL
        self.subclass_id=id(self)&((1<<(ctypes.sizeof(uintptr)*8))-1)
        root.update_idletasks()
        # The wrapper accepts drops on the title/main surface, descendants accept drops on controls.
        def descendants(w):
            yield w
            for child in w.winfo_children():yield from descendants(child)
        root_id=root.winfo_id();ids=[self.user.GetParent(root_id),root_id]+[w.winfo_id() for w in descendants(root)]
        for hwnd in dict.fromkeys(h for h in ids if h):
            if self.comctl.SetWindowSubclass(hwnd,self.callback,self.subclass_id,0):
                self.shell.DragAcceptFiles(hwnd,True);self.handles.append(hwnd)
        self.enabled=bool(self.handles)

    def window_proc(self,hwnd,msg,wparam,lparam,subclass_id,ref_data):
        if msg!=WM_DROPFILES:return self.comctl.DefSubclassProc(hwnd,msg,wparam,lparam)
        paths=[]
        try:
            count=self.shell.DragQueryFileW(wparam,DROP_COUNT,None,0)
            for i in range(count):
                size=self.shell.DragQueryFileW(wparam,i,None,0);buf=ctypes.create_unicode_buffer(size+1)
                self.shell.DragQueryFileW(wparam,i,buf,len(buf));paths.append(buf.value)
        finally:self.shell.DragFinish(wparam)
        if paths:
            try:self.root.after_idle(self.on_paths,paths)
            except Exception:pass
        return 0

    def close(self):
        if not self.enabled:return
        for h in reversed(self.handles):
            if self.user.IsWindow(h):
                self.shell.DragAcceptFiles(h,False);self.comctl.RemoveWindowSubclass(h,self.callback,self.subclass_id)
        self.handles=[];self.enabled=False
