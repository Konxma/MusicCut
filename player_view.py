"""MusicCut's non-modal listening window. Audio outlives the window."""
from pathlib import Path
import threading
from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk
from tkinter.font import Font
from archive_import import AUDIO_SUFFIXES
from engine import BASE, tc
import player_art
import player_library
import storage
from windows_drop import WindowsDrop
import preferences as prefs
from preferences import tr
from player import title
import ui


def icons(master):
    names=('player','play','pause','prev','next','stop','sound','mute','repeat','shuffle')
    with Image.open(BASE/f'player-{prefs.theme}.png') as sheet:
        return {name:ImageTk.PhotoImage(sheet.crop((i*24,0,i*24+24,24)),master=master)
                for i,name in enumerate(names)}


def read_cover(path):
    return player_art.preview(path)[0]


class Slider(tk.Canvas):
    """Click to set a value, or drag for a preview and commit once on release."""
    def __init__(self,master,command,preview=None,width=120):
        super().__init__(master,bg=ui.SURFACE,width=width,height=24,highlightthickness=0,cursor='hand2')
        self.command=command
        self.preview=preview
        self.dragging=False
        self.value=0
        self.last_paint=None
        self.bar=self.create_line(0,12,1,12,fill=ui.LINE,width=4,capstyle='round')
        self.fill=self.create_line(0,12,1,12,fill=ui.ACCENT,width=4,capstyle='round')
        self.dot=self.create_oval(0,7,10,17,fill=ui.ACCENT,outline='')
        self.bind('<Button-1>',self.slide)
        self.bind('<B1-Motion>',self.slide)
        self.bind('<ButtonRelease-1>',self.release)
        self.hover_space=lambda x,y:self.command(self.fraction(x))

    def fraction(self,x):
        return max(0,min(1,(x-6)/max(1,self.winfo_width()-12)))

    def slide(self,event):
        self.dragging=True
        self.paint(self.fraction(event.x))
        (self.preview or self.command)(self.value)

    def release(self,event):
        if not self.dragging:return
        self.dragging=False
        self.command(self.fraction(event.x))

    def paint(self,value):
        self.value=max(0,min(1,value))
        right=max(6,self.winfo_width()-6)
        x=round(6+(right-6)*self.value)
        if self.last_paint==(right,x):return
        self.last_paint=(right,x)
        self.coords(self.bar,6,12,right,12)
        self.coords(self.fill,6,12,x,12)
        self.coords(self.dot,x-5,7,x+5,17)


class PlayerWindow(tk.Toplevel):
    def __init__(self,player):
        app=player.app
        super().__init__(app)
        self.withdraw()
        self.title(tr('MusicCut · Player','MusicCut · Плеєр'))
        self.configure(bg=ui.SURFACE)
        self.p=player
        self.active=None
        self.cover_image=None
        self.last_state=None
        self.art_token=None
        self.art_worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix='musiccut-cover')
        self.art_job=None
        self.custom=False
        self.frame_size=None
        self.in_library=False
        self.entries=[]
        self.scan=None
        self.drag_row=None
        self.images=app.transport_icons
        self.protocol('WM_DELETE_WINDOW',player.hide)
        ui.dark_title(self)
        self.minsize(600,515)
        w,h=min(746,self.winfo_screenwidth()-40),min(660,self.winfo_screenheight()-90)
        x=max(0,min(self.winfo_screenwidth()-w-16,app.winfo_rootx()+(app.winfo_width()-w)//2))
        y=max(0,min(self.winfo_screenheight()-h-55,app.winfo_rooty()+(app.winfo_height()-h)//2))
        self.geometry(f'{w}x{h}+{x}+{y}')
        frame=ttk.Frame(self,padding=(16,12,16,10))
        frame.pack(fill='both',expand=True)
        def row(pady=0,side='top'):
            f=ttk.Frame(frame)
            f.pack(side=side,fill='x',pady=pady)
            return f
        def btn(f,text,cmd,icon=None,side='left',style='Choice.TButton'):
            opts=dict(image=self.images[icon],compound='left') if icon else {}
            b=ui.button(f,text,cmd,style,width=-1,**opts)
            b.pack(side=side,padx=3)
            return b
        top=row((0,10))
        ttk.Label(top,text=tr('Player','Плеєр'),style='Brand.TLabel').pack(side='left')
        self.timeline_btn=btn(top,tr('Add timeline','Додати доріжку'),lambda:app.to_player(True),side='right')
        self.history_btn=btn(top,tr('History','Історія'),app.download_history,side='right')
        btn(top,tr('Add files','Додати файли'),self.files,side='right')
        artrow=row()
        self.art=tk.Canvas(artrow,width=112,height=112,bg=ui.TIMELINE,highlightthickness=0,cursor='hand2')
        self.art.pack(side='left',padx=(0,16))
        self.art.bind('<Button-1>',lambda e:self.choose_cover())
        self.art.hover_space=lambda x,y:self.choose_cover()
        self.art.bind('<Button-3>',self.art_menu)
        info=ttk.Frame(artrow)
        info.pack(side='left',fill='x',expand=True)
        self.state_label=ttk.Label(info,width=1,foreground=ui.ACCENT,font=('Segoe UI Semibold',10))
        self.state_label.pack(fill='x')
        self.song=ttk.Label(info,style='Brand.TLabel',width=1)
        self.song.pack(fill='x')
        self.artist=ttk.Label(info,width=1,style='Meta.TLabel')
        self.artist.pack(fill='x')
        # Size passes must not allocate/deallocate Tcl fonts or reconfigure
        # the geometry of the window while Windows is resizing it.
        style=ttk.Style(self)
        self.label_fonts=[Font(self,font=style.lookup(s,'font')) for s in ('Brand.TLabel','Meta.TLabel')]
        actions=ttk.Frame(info)
        actions.pack(fill='x',pady=(6,0))
        self.change_btn=btn(actions,tr('Change cover','Змінити обкладинку'),self.choose_cover)
        self.save_btn=btn(actions,tr('Save with cover','Зберегти з обкладинкою'),self.save_art)
        self.more_btn=btn(actions,'…',self.art_menu)
        seek=row((8,4))
        self.elapsed=ttk.Label(seek,text='00:00',style='SmallTime.TLabel')
        self.elapsed.pack(side='left')
        self.length=ttk.Label(seek,text='00:00',style='SmallTime.TLabel')
        self.length.pack(side='right')
        self.seek=Slider(seek,self.seek_to,self.preview)
        self.seek.pack(side='left',fill='x',expand=True,padx=8)
        controls=row((0,8))
        self.prev=btn(controls,'',lambda:player.next_track(-1),'prev')
        self.play=btn(controls,tr('Play','Грати'),player.toggle,'play',style='Primary.TButton')
        self.next=btn(controls,'',player.next_track,'next')
        self.stop=btn(controls,'',player.stop,'stop')
        self.percent=ttk.Label(controls,style='SmallTime.TLabel',width=5,anchor='e')
        self.percent.pack(side='right')
        self.volume=Slider(controls,lambda v:player.set_volume(v*100),width=128)
        self.volume.pack(side='right')
        self.volume.bind('<MouseWheel>',lambda e:player.set_volume(player.volume+(5 if e.delta>0 else -5)))
        self.mute=btn(controls,'',player.mute,'sound','right','Quiet.TButton')
        ui.line(frame)
        queue_bar=row((8,6))
        self.queue_btn=btn(queue_bar,tr('Queue','Черга'),lambda:self.show_library(False),style='Current.TButton')
        self.library_btn=btn(queue_bar,tr('Downloads','Завантажені'),lambda:self.show_library(True))
        self.queue_tools=ttk.Frame(queue_bar)
        self.queue_tools.pack(side='right',fill='x',expand=True)
        self.repeat=btn(self.queue_tools,'',player.cycle_repeat,'repeat','right')
        self.shuffle=btn(self.queue_tools,tr('Shuffle','Перемішати'),player.shuffle,'shuffle','right')
        self.summary=ttk.Label(self.queue_tools,style='Meta.TLabel',anchor='center',width=1)
        self.summary.pack(side='left',fill='x',expand=True)
        self.library_tools=ttk.Frame(queue_bar)
        self.reload_btn=btn(self.library_tools,tr('Refresh','Оновити'),self.scan_library,side='right')
        ttk.Label(self.library_tools,text=tr('Search','Пошук'),style='Meta.TLabel').pack(side='left',padx=6)
        self.search=tk.StringVar(master=self)
        self.entry=ttk.Entry(self.library_tools,width=8,textvariable=self.search)
        self.entry.pack(side='left',expand=True,fill='x',padx=4)
        self.search.trace_add('write',lambda *_:self.filter_library())
        self.note=ttk.Label(frame,text=player.message,style='Meta.TLabel',width=1)
        self.note.pack(side='bottom',fill='x',pady=(6,0))
        foot=row((7,0),'bottom')
        self.bottom=bottom=ttk.Frame(foot)
        bottom.pack(fill='x')
        self.lib_bottom=ttk.Frame(foot)
        self.add_btn=btn(self.lib_bottom,tr('Add to queue','У чергу'),self.add_selected,style='Primary.TButton')
        self.all_btn=btn(self.lib_bottom,tr('Select all','Вибрати все'),self.select_all_downloads)
        self.trash_btn=btn(self.lib_bottom,tr('Recycle…','У Кошик…'),self.trash,side='right',style='Danger.TButton')
        self.up=btn(bottom,tr('Move up','Раніше'),lambda:self.move(-1))
        self.down=btn(bottom,tr('Move down','Пізніше'),lambda:self.move(1))
        self.clear=btn(bottom,tr('Clear queue','Очистити чергу'),self.clear_queue,side='right')
        self.remove=btn(bottom,tr('Remove','Вилучити'),self.remove_selected,side='right')
        self.table=table=ttk.Frame(frame)
        table.pack(fill='both',expand=True)
        self.lib_table=ttk.Frame(frame)
        self.library=lib=ttk.Treeview(self.lib_table,columns=('song','artist','album','length'),show='headings',height=2,selectmode='extended')
        for k,label,width in [('song',tr('Track','Трек'),245),('artist',tr('Artist','Виконавець'),140),
                              ('album',tr('Album','Альбом'),140),('length',tr('Time','Час'),72)]:
            anchor='e' if k=='length' else 'w'
            lib.column(k,width=width,minwidth=44,stretch=k!='length',anchor=anchor)
            lib.heading(k,text=label,anchor=anchor)
        bar=ttk.Scrollbar(self.lib_table,command=lib.yview)
        bar.pack(side='right',fill='y')
        lib.configure(yscrollcommand=bar.set)
        lib.pack(fill='both',expand=True)
        lib.bind('<<TreeviewSelect>>',self.library_selected)
        lib.bind('<Control-a>',self.select_all_downloads)
        lib.bind('<Return>',lambda e:self.add_selected())
        lib.bind('<Double-1>',lambda e:self.play_download(lib.identify_row(e.y)))
        lib.bind('<Delete>',lambda e:self.trash())
        lib.hover_space=lambda x,y:self.play_download(lib.identify_row(y))
        ui.bind_title_copy(lib,lambda i:self.entries[int(i)].title,player.note,
                           lambda i:self.entries[int(i)].url,self.add_selected)
        tree=self.tree=ttk.Treeview(table,columns=('n','title','artist','length'),show='headings',height=2,selectmode='extended')
        for key,label,width,stretch in [('n','#',44,False),('title',tr('Track','Трек'),250,True),
                                        ('artist',tr('Artist','Виконавець'),140,True),('length',tr('Time','Час'),82,False)]:
            anchor='e' if key=='length' else 'w'
            tree.column(key,width=width,minwidth=36,stretch=stretch,anchor=anchor)
            tree.heading(key,text=label,anchor=anchor)
        sb=ttk.Scrollbar(table,command=tree.yview)
        sb.pack(side='right',fill='y')
        tree.configure(yscrollcommand=sb.set)
        tree.pack(fill='both',expand=True)
        tree.tag_configure('current',foreground=ui.ACCENT,font=('Segoe UI Semibold',10))
        tree.bind('<<TreeviewSelect>>',self.selected)
        tree.bind('<Double-1>',lambda e:self.play_row(tree.identify_row(e.y)))
        tree.bind('<Return>',lambda e:self.play_row(tree.focus()))
        tree.hover_space=lambda x,y:self.play_row(tree.identify_row(y),toggle=True)
        tree.bind('<Control-a>',lambda e:tree.selection_set(tree.get_children()))
        tree.bind('<Delete>',lambda e:self.remove_selected())
        tree.bind('<Control-Up>',lambda e:self.move(-1))
        tree.bind('<Control-Down>',lambda e:self.move(1))
        tree.bind('<ButtonPress-1>',self.press_row)
        tree.bind('<B1-Motion>',self.move_row)
        tree.bind('<ButtonRelease-1>',self.drop_row)
        menu=ui.bind_title_copy(tree,lambda i:title(player.tracks[int(i)]),player.note,
                                lambda i:player.tracks[int(i)].source_url)
        menu.add_separator()
        menu.add_command(label=tr('Change cover…','Змінити обкладинку…'),command=self.choose_for_row)
        menu.add_command(label=tr('Save with cover…','Зберегти з обкладинкою…'),command=self.save_row)
        menu.add_command(label=tr('Remove from queue','Вилучити з черги'),command=self.remove_selected)
        self.bind('<Escape>',lambda e:player.hide())
        for key,fn in (('<space>',player.toggle),('<Left>',lambda:player.seek(player.offset-5)),
                       ('<Right>',lambda:player.seek(player.offset+5)),('<Control-Left>',lambda:player.next_track(-1)),
                       ('<Control-Right>',player.next_track)):
            self.bind(key,lambda e,fn=fn:fn() if e.widget is not self.entry else None)
        self.render()
        self.refresh()
        self.drop=WindowsDrop(self,self.dropped)

    def files(self):
        pattern=' '.join('*'+s for s in sorted(AUDIO_SUFFIXES|{'.zip'}))
        paths=filedialog.askopenfilenames(parent=self,title=tr('Add to player','Додати до плеєра'),
                                          filetypes=[(tr('Audio and ZIP','Аудіофайли та ZIP'),pattern)])
        if paths:self.dropped(paths)

    def dropped(self,paths):
        audio=[s for s in paths if Path(s).suffix.lower() in AUDIO_SUFFIXES|{'.zip'}]
        images=[s for s in paths if Path(s).suffix.lower() in player_art.IMAGES]
        if audio:
            self.show_library(False)
            self.p.add_files(audio)
        elif len(images)==1 and self.p.current and not self.p.file_job:
            self.p.change_cover(self.p.current,images[0])
        else:
            self.p.note(tr('Drop audio, a ZIP or one cover for the current song.',
                           'Перетягни аудіо, ZIP або одну обкладинку для поточної пісні.'))

    def press_row(self,e):
        key=self.tree.identify_row(e.y)
        self.drag_row=(key,e.y) if key and self.tree.identify_region(e.x,e.y)=='cell' and not e.state&5 else None

    def move_row(self,e):
        if self.drag_row and abs(e.y-self.drag_row[1])>=5:
            self.tree.configure(cursor='fleur')
            if e.y<34:self.tree.yview_scroll(-1,'units')
            elif e.y>self.tree.winfo_height()-8:self.tree.yview_scroll(1,'units')
            target=self.tree.identify_row(e.y)
            if target:self.tree.selection_set(target)
            return 'break'

    def drop_row(self,e):
        start=self.drag_row
        self.drag_row=None
        self.tree.configure(cursor='')
        if not start or abs(e.y-start[1])<5:return
        target=self.tree.identify_row(e.y)
        if target and target!=start[0]:
            self.p.move(int(start[0]),int(target)-int(start[0]))
            self.select(int(target))
        return 'break'

    def choose_for_row(self):
        ids=self.tree.selection()
        if len(ids)==1:self.choose_cover(self.p.tracks[int(ids[0])])

    def save_row(self):
        ids=self.tree.selection()
        if len(ids)==1:self.save_art(c=self.p.tracks[int(ids[0])])

    def choose_cover(self,c=None):
        c=c or self.p.current
        if not c or self.p.file_job:return
        path=filedialog.askopenfilename(parent=self,title=tr('Choose a cover','Вибери обкладинку'),
                                        filetypes=[('JPG, PNG, WebP','*.jpg *.jpeg *.png *.webp')])
        if path:self.p.change_cover(c,path)

    def art_menu(self,e=None):
        c=self.p.current
        if not c or self.p.file_job:return
        menu=tk.Menu(self,tearoff=False,bg=ui.SURFACE,fg=ui.INK,activebackground=ui.SELECTED,activeforeground=ui.INK)
        menu.add_command(label=tr('Change cover…','Змінити обкладинку…'),command=lambda:self.choose_cover(c))
        menu.add_command(label=tr('Save picture as…','Зберегти зображення…'),command=lambda:self.save_art(True,c),
                         state='normal' if self.cover_image else 'disabled')
        menu.add_command(label=tr('Restore original','Повернути оригінал'),command=lambda:self.p.change_cover(c,None),
                         state='normal' if self.custom else 'disabled')
        try:
            if e:menu.tk_popup(e.x_root,e.y_root)
            else:menu.tk_popup(self.more_btn.winfo_rootx(),self.more_btn.winfo_rooty()+self.more_btn.winfo_height())
        finally:menu.destroy()

    def save_art(self,picture=False,c=None):
        c=c or self.p.current
        if not c or self.p.file_job:return
        ext='.jpg' if picture else player_art.extension(c)
        name=Path(c.path).stem+('' if picture else tr(' (cover)',' (обкладинка)'))+ext
        caption=tr('Save picture','Зберегти зображення') if picture else tr('Save a copy with cover','Зберегти копію з обкладинкою')
        path=filedialog.asksaveasfilename(parent=self,title=caption,defaultextension=ext,initialfile=name,
                  initialdir=storage.initial(self,'Exports'),filetypes=[(ext[1:].upper(),'*'+ext)],confirmoverwrite=False)
        if path:self.p.save_with_cover(c,path,picture)

    def show_library(self,enable):
        if self.in_library==enable:return
        self.in_library=enable
        self.queue_btn.configure(style='Choice.TButton' if enable else 'Current.TButton')
        self.library_btn.configure(style='Current.TButton' if enable else 'Choice.TButton')
        for standard,library,opts in ((self.table,self.lib_table,dict(fill='both',expand=True)),
                                     (self.bottom,self.lib_bottom,dict(fill='x')),
                                     (self.queue_tools,self.library_tools,dict(fill='x',expand=True,side='right'))):
            (standard if enable else library).pack_forget()
            (library if enable else standard).pack(**opts)
        if enable:
            self.scan_library()
            self.library.focus_set()
        else:
            if self.scan:self.scan.set();self.scan=None
            self.note.configure(text=self.p.message or self.hint())
            self.tree.focus_set()

    def scan_library(self):
        if self.scan:self.scan.set()
        self.scan=token=threading.Event()
        self.reload_btn.configure(state='disabled')
        self.note.configure(text=tr('Looking for local files…','Шукаю збережені файли…'))
        self.library_selected()
        events=self.p.events
        def read():
            try:entries=player_library.downloads(token)
            except Exception as exc:entries=str(exc)
            if not token.is_set():events.put(('library',token,entries))
        threading.Thread(target=read,daemon=True,name='musiccut-library').start()

    def library_ready(self,token,entries):
        if self.scan is not token:return
        self.scan=None
        self.reload_btn.configure(state='normal')
        self.entries=[] if isinstance(entries,str) else entries
        self.filter_library()
        if isinstance(entries,str):self.p.note(entries)

    def filter_library(self):
        tree=self.library
        words=self.search.get().strip().casefold().split()
        tree.delete(*tree.get_children())
        for i,t in enumerate(self.entries):
            if words and not all(w in f'{t.title} {t.artist} {t.album} {t.item.name}'.casefold() for w in words):continue
            tree.insert('','end',iid=str(i),values=(t.title,t.artist or '—',t.album or '—',tc(t.duration) if t.duration else '—'))
        self.library_selected()

    def library_selected(self,e=None):
        chosen=[self.entries[int(k)] for k in self.library.selection()]
        ready=not self.scan and not self.p.file_job
        count=len(self.library.get_children())
        can_trash=all(isinstance(t.item,Path) for t in chosen)
        for btn,ok in ((self.all_btn,count),(self.add_btn,chosen),(self.trash_btn,chosen and can_trash and not self.p.loading)):
            btn.configure(state='normal' if ready and ok else 'disabled')
        if not self.in_library or not ready or self.p.loading:return
        if not count:msg=tr('No matches','Збігів немає') if self.entries else tr('No saved downloads yet','Збережених завантажень ще немає')
        elif not can_trash:msg=tr('ZIP entries can be played. The archive stays intact.','Треки із ZIP можна слухати. Архів залишається цілим.')
        else:msg=tr(f'Selected {len(chosen)} of {count}   ·   Double-click to play',
                    f'Вибрано {len(chosen)} із {count}   ·   Подвійний клік для відтворення')
        self.note.configure(text=msg)

    def select_all_downloads(self,e=None):
        self.library.selection_set(self.library.get_children())
        self.library_selected()
        return 'break'

    def add_selected(self,play=False):
        if self.scan or self.p.file_job:return 'break'
        selected=[self.entries[int(k)] for k in self.library.selection()]
        if selected:
            self.show_library(False)
            self.p.add_files([t.item for t in selected],[t.metadata() for t in selected],play)
        return 'break'

    def play_download(self,key):
        if key:
            self.library.selection_set(key)
            return self.add_selected(True)

    def trash(self):
        if self.p.file_job or self.scan or self.p.loading:return 'break'
        items=[self.entries[int(k)].item for k in self.library.selection()]
        if not items or any(not isinstance(i,Path) for i in items):return 'break'
        detail='\n'.join(str(p) for p in items[:4])+('\n…' if len(items)>4 else '')
        prompt=tr(f'Move {len(items)} file(s) to the Windows Recycle Bin and remove them from the queue?',
                  f'Перемістити файли ({len(items)}) у Кошик Windows та вилучити їх із черги?')
        if messagebox.askyesno(tr('Remove downloads','Видалити завантаження'),prompt+'\n\n'+detail,
                               parent=self,icon='warning',default='no'):
            self.p.trash_downloads(items)
        return 'break'

    def destroy(self):
        if hasattr(self,'drop'):self.drop.close()
        if self.scan:self.scan.set()
        self.art_token=self.scan=None
        self.art_worker.shutdown(wait=False,cancel_futures=True)
        self.search=None
        self.label_fonts=[]
        self.cover_image=None
        self.images=None
        super().destroy()

    def hint(self):
        return tr('Drop songs, a ZIP or a cover here.','Перетягни сюди пісні, ZIP або обкладинку.')

    def labels(self):
        c=self.p.current
        texts=(title(c),'   ·   '.join(s for s in (c.artist,c.album) if s)) if c else (
            tr('Queue is empty','Черга порожня'),
            tr('Add files or choose Downloads.','Додай файли або відкрий «Завантажені».'))
        for label,text,font in zip((self.song,self.artist),texts,self.label_fonts):
            width=label.winfo_width()
            clean=' '.join(text.split())[:300]
            if width>8:
                clean=ui.elide(clean,width-5,font)
            if label.cget('text')!=clean:label.configure(text=clean)

    def poll(self):
        self.drop.poll()
        if self.p.window is not self or not self.winfo_ismapped():return
        size=(self.winfo_width(),self.winfo_height())
        if size!=self.frame_size:
            self.frame_size=size
            self.labels()
            self.volume.paint(self.volume.value)
            self.seek.paint(self.seek.value)

    def cover(self):
        self.art.delete('all')
        self.art_token=token=object()
        self.cover_image=None
        self.custom=False
        self.save_btn.configure(state='disabled')
        for i,h in enumerate((12,26,42,20,32,52,66,44,26,36,16)):
            x=21+i*7
            self.art.create_line(x,56-h/2,x,56+h/2,width=4,capstyle='round',fill=ui.ACCENT)
        if not self.p.current:return
        path=self.p.current.path
        events=self.p.events
        def read():
            try:result=player_art.preview(path)
            except Exception:result=(None,False)
            events.put(('cover',token,result))
        if self.art_job:self.art_job.cancel()
        self.art_job=self.art_worker.submit(read)

    def cover_ready(self,token,result):
        if token is not self.art_token:return
        image,self.custom=result
        if image is None:return
        self.cover_image=ImageTk.PhotoImage(image,master=self)
        self.art.delete('all')
        self.art.create_image(0,0,anchor='nw',image=self.cover_image)
        self.save_btn.configure(state='disabled' if self.p.file_job else 'normal')

    def play_row(self,key,toggle=False):
        if key:
            if toggle and int(key)==self.p.index():self.p.toggle()
            else:self.p.play(int(key))
        else:self.p.toggle()
        return 'break'

    def move(self,delta):
        ids=self.tree.selection()
        if len(ids)==1:
            i=int(ids[0])
            if 0<=i+delta<len(self.p.tracks):
                self.p.move(i,delta)
                self.select(i+delta)
        return 'break'

    def remove_selected(self):
        self.p.remove(map(int,self.tree.selection()))
        return 'break'

    def clear_queue(self):
        if self.p.tracks and messagebox.askyesno(self.title(),
                tr('Clear the queue? Your files and timeline will stay intact.',
                   'Очистити чергу? Файли й доріжка залишаться без змін.'),parent=self):
            self.p.remove(range(len(self.p.tracks)))

    def seek_to(self,fraction):
        if self.p.current:self.p.seek(fraction*self.p.current.length)
        self.refresh()

    def preview(self,fraction):
        if self.p.current:self.elapsed.configure(text=tc(fraction*self.p.current.length))

    def selected(self,event=None):
        ids=self.tree.selection()
        one=int(ids[0]) if len(ids)==1 else -1
        for b,ok in ((self.up,one>0),(self.down,0<=one<len(self.p.tracks)-1),(self.remove,ids)):
            b.configure(state='normal' if ok else 'disabled')

    def select(self,index):
        key=str(index)
        self.tree.selection_set(key)
        self.tree.see(key)
        self.tree.focus(key)

    def render(self):
        self.drag_row=None
        self.tree.configure(cursor='')
        self.tree.delete(*self.tree.get_children())
        for i,c in enumerate(self.p.tracks):
            self.tree.insert('','end',iid=str(i),values=(f'{i+1:02}',title(c),c.artist or '—',tc(c.length)))
        self.summary.configure(text=f'{len(self.p.tracks)}  ·  {tc(sum(c.length for c in self.p.tracks))}')
        if not self.p.message:self.note.configure(text=self.hint())
        for b in (self.prev,self.play,self.next,self.stop,self.clear):
            b.configure(state='normal' if self.p.tracks else 'disabled')
        self.shuffle.configure(state='normal' if len(self.p.tracks)>1 else 'disabled')
        self.active=None
        self.last_state=None
        self.selected()

    def refresh(self):
        p=self.p
        c=p.current
        state=(id(c),bool(p.proc),p.repeat,p.volume,bool(p.app.clips),p.app.busy,bool(p.offset),
               bool(p.file_job),bool(p.loading))
        if self.last_state!=state:
            if self.active is not c or self.last_state is None:
                if self.active and p.index(self.active)>=0:self.tree.item(str(p.index(self.active)),tags=())
                self.active=c
                if c:
                    self.tree.item(str(p.index()),tags=('current',))
                    self.select(p.index())
                self.labels()
                self.cover()
                self.length.configure(text=tc(c.length if c else 0))
                self.seek.dragging=False
            self.last_state=state
            caption=tr('Playing','Відтворення') if p.proc else tr('Paused','Пауза') if p.offset else tr('Ready','Готово')
            if c and p.offset>=c.length:caption=tr('Finished','Завершено')
            self.state_label.configure(text=(caption if c else 'MusicCut')+
                                       (f'   ·   {p.index()+1} / {len(p.tracks)}   ·   {c.codec.upper()}' if c else ''))
            self.play.configure(text=tr('Pause','Пауза') if p.proc else tr('Play','Грати'),
                                image=self.images['pause' if p.proc else 'play'])
            self.mute.configure(image=self.images['sound' if p.volume else 'mute'])
            if not self.volume.dragging:self.volume.paint(p.volume/100)
            self.percent.configure(text=f'{p.volume}%')
            self.repeat.configure(text={'off':tr('Repeat off','Без повтору'),'one':tr('Repeat one','Повтор треку'),
                                        'all':tr('Repeat all','Повтор усіх')}[p.repeat],
                                  style='Choice.TButton' if p.repeat=='off' else 'Current.TButton')
            self.timeline_btn.configure(state='normal' if p.app.clips and not p.app.busy else 'disabled')
            self.history_btn.configure(state='disabled' if p.app.busy else 'normal')
            for btn in (self.change_btn,self.more_btn):
                btn.configure(state='normal' if c and not p.file_job else 'disabled')
            self.save_btn.configure(state='normal' if self.cover_image and not p.file_job else 'disabled')
            if self.in_library:self.library_selected()
        if not self.seek.dragging:
            self.elapsed.configure(text=tc(p.offset))
            self.seek.paint(p.offset/c.length if c and c.length else 0)
