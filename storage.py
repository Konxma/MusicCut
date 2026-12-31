"""Locations chosen by the user, independent of the application runtime."""
import os, tempfile, json
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import preferences as prefs
from preferences import tr
import ui

def standard():
    if os.getenv('MUSICCUT_PREFS'):return prefs.path.parent/'MusicCut files'
    base=Path.home()/'Music'
    if os.name=='nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders') as key:
                base=Path(os.path.expandvars(winreg.QueryValueEx(key,'My Music')[0]))
        except OSError:pass
    return base/'MusicCut'

def root():
    try:
        p=Path(json.loads((prefs.path.parent/'storage.json').read_text('utf8'))['folder'])
        if p.is_absolute():return p
    except (OSError,TypeError,ValueError,KeyError):pass
    return standard()

def ensure(p):
    p=Path(p)
    p.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=p,prefix='.musiccut-'):pass
    return p

def set_root(p):
    p=ensure(Path(p).resolve())
    prefs.path.parent.mkdir(parents=True,exist_ok=True)
    tmp=prefs.path.parent/f'storage-{os.getpid()}.tmp'
    try:
        tmp.write_text(json.dumps(dict(folder=str(p)),ensure_ascii=False),'utf8')
        tmp.replace(prefs.path.parent/'storage.json')
    finally:tmp.unlink(missing_ok=True)

def initial(parent,kind):
    try:return str(ensure(root()/kind))
    except OSError as exc:
        messagebox.showwarning(tr('Folder unavailable','Папка недоступна'),str(exc),parent=parent)
        return str(Path.home())

def timeline_path():
    return prefs.path.parent/'timeline.json'

def save_timeline(rows):
    """An empty timeline is deliberate too. Only store references to files."""
    target=timeline_path()
    target.parent.mkdir(parents=True,exist_ok=True)
    tmp=target.with_suffix(f'.{os.getpid()}.tmp')
    try:
        with tmp.open('w',encoding='utf8') as file:
            json.dump(dict(version=1,clips=rows),file,ensure_ascii=False)
            file.flush();os.fsync(file.fileno())
        os.replace(tmp,target)
    finally:tmp.unlink(missing_ok=True)

def last_timeline():
    from link_engine import read_history,track_url
    try:
        data=json.loads(timeline_path().read_text('utf8'))
        if not isinstance(data,dict) or data.get('version')!=1 or not isinstance(data.get('clips'),list):
            raise ValueError('Invalid timeline')
        return data['clips']
    except FileNotFoundError:
        # Versions through 1.9.6 kept only download history. Recover the last
        # completed timeline import once; do not combine unrelated albums.
        latest=max(read_history(),key=lambda pair:pair[1]['updated'],default=None)
        if not latest:return []
        uid,record=latest
        if record['target'] not in ('timeline','both') or record.get('errors'):return []
        rows=[]
        for i,t in enumerate(record['tracks'],1):
            path=record['results'].get(str(i))
            if not path:return []
            rows.append(dict(path=path,source_url=track_url(t,record.get('url')),history_key=f'{uid}:{i}'))
        return rows

def settings(parent):
    win=tk.Toplevel(parent);win.withdraw();win.transient(parent);ui.dark_title(win)
    win.title(tr('Save location','Папка збереження'));win.resizable(False,False)
    body=ttk.Frame(win,padding=22);body.pack(fill='both',expand=True)
    ttk.Label(body,text=win.title(),style='Brand.TLabel').pack(anchor='w')
    value=tk.StringVar(win,value=str(root()))
    entry=ttk.Entry(body,textvariable=value,width=64,font=(ui.FONT,10))
    entry.pack(fill='x',pady=(14,10));entry.xview_moveto(1)
    def choose():
        path=Path(value.get())
        folder=filedialog.askdirectory(parent=win,initialdir=str(path if path.is_dir() else Path.home()),title=win.title())
        if folder:value.set(folder);entry.xview_moveto(1)
    def close():
        win.grab_release();win.destroy()
        if parent.winfo_exists() and isinstance(parent,tk.Toplevel):parent.grab_set()
    def apply(save):
        try:
            p=Path(value.get().strip()).expanduser()
            if not p.is_absolute():raise ValueError(tr('Select an absolute path','Вибери повний шлях до папки'))
            if save:set_root(p)
            else:os.startfile(str(ensure(p).resolve()),'explore');return
        except (ValueError,OSError,RuntimeError) as e:messagebox.showerror(win.title(),str(e),parent=win);return
        if hasattr(parent,'status'):parent.status.set(tr('Save location','Папка збереження')+' · '+str(root()))
        if hasattr(parent,'location'):parent.location()
        close()
    row=ttk.Frame(body);row.pack(fill='x')
    ui.button(row,tr('Choose…','Вибрати…'),choose).pack(side='left')
    ui.button(row,tr('Open folder','Відкрити папку'),lambda:apply(False)).pack(side='left',padx=6)
    ui.button(row,tr('Reset','Стандартна'),lambda:value.set(str(standard())),'Quiet.TButton').pack(side='right')
    ttk.Label(body,style='Meta.TLabel',wraplength=490,justify='left',text=tr(
        'Downloads holds albums and ZIP files. Exports holds mixes, Projects holds projects and ImportedAudio holds extracted audio. Existing files and unfinished jobs keep their original paths.',
        'Downloads — альбоми й ZIP, Exports — експорт, Projects — проєкти, ImportedAudio — розпаковані треки. Старі файли та розпочаті завантаження залишаться за попередніми шляхами.')).pack(anchor='w',pady=16)
    bottom=ttk.Frame(body);bottom.pack(fill='x')
    ui.button(bottom,tr('Save','Зберегти'),lambda:apply(True),'Primary.TButton').pack(side='right')
    ui.button(bottom,tr('Cancel','Скасувати'),close).pack(side='right',padx=6)
    win.protocol('WM_DELETE_WINDOW',close);win.bind('<Escape>',lambda e:close());win.bind('<Return>',lambda e:apply(True))
    win.update_idletasks()
    win.geometry(f'+{max(0,parent.winfo_rootx()+(parent.winfo_width()-win.winfo_reqwidth())//2)}+{max(0,parent.winfo_rooty()+(parent.winfo_height()-win.winfo_reqheight())//2)}')
    win.deiconify();win.grab_set();win.focus_set()
    return win
