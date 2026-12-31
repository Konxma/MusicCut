"""MusicCut's non-modal listening window. Audio outlives the window."""
import base64
import io
from concurrent.futures import ThreadPoolExecutor
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageOps
from archive_import import AUDIO_SUFFIXES
from engine import BASE, tc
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
    """Optional local front cover. Never resolve a tag as an external URL."""
    import mutagen
    from mutagen.flac import Picture
    audio=mutagen.File(path)
    tags=getattr(audio,'tags',None) or {}
    pictures=getattr(audio,'pictures',[]) or (tags.getall('APIC') if hasattr(tags,'getall') else [])
    if pictures:
        data=next((p for p in pictures if p.type==3),pictures[0]).data
    elif tags.get('covr'):
        data=bytes(tags['covr'][0])
    elif tags.get('metadata_block_picture'):
        content=tags['metadata_block_picture'][0]
        if len(content)>12*1024**2:return None
        data=Picture(base64.b64decode(content)).data
    else:return None
    if len(data)>8*1024**2:return None
    with Image.open(io.BytesIO(data),formats=['PNG','JPEG','WEBP']) as im:
        if im.width*im.height>16000000:return None
        return ImageOps.fit(im.convert('RGB'),(112,112),method=Image.Resampling.LANCZOS)


class Slider(tk.Canvas):
    """Click to set a value, or drag for a preview and commit once on release."""
    def __init__(self,master,command,preview=None,width=120):
        super().__init__(master,bg=ui.SURFACE,width=width,height=24,highlightthickness=0,cursor='hand2')
        self.command=command
        self.preview=preview
        self.dragging=False
        self.value=0
        self.bind('<Configure>',lambda e:self.paint(self.value))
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
        self.delete('all')
        self.create_line(6,12,right,12,fill=ui.LINE,width=4,capstyle='round')
        self.create_line(6,12,x,12,fill=ui.ACCENT,width=4,capstyle='round')
        self.create_oval(x-5,7,x+5,17,fill=ui.ACCENT,outline='')


class PlayerWindow(tk.Toplevel):
    def __init__(self,player):
        app=player.app
        super().__init__(app)
        self.withdraw()
        self.transient(app)
        self.title(tr('MusicCut · Player','MusicCut · Плеєр'))
        self.configure(bg=ui.SURFACE)
        self.p=player
        self.active=None
        self.cover_image=None
        self.last_state=None
        self.art_token=None
        self.art_worker=ThreadPoolExecutor(max_workers=1,thread_name_prefix='musiccut-cover')
        self.art_job=None
        self.images=app.transport_icons
        self.protocol('WM_DELETE_WINDOW',player.hide)
        ui.dark_title(self)
        self.minsize(600,515)
        w,h=660,min(636,self.winfo_screenheight()-90)
        x=max(0,min(self.winfo_screenwidth()-w-16,app.winfo_rootx()+(app.winfo_width()-w)//2))
        y=max(0,min(self.winfo_screenheight()-h-55,app.winfo_rooty()+(app.winfo_height()-h)//2))
        self.geometry(f'{w}x{h}+{x}+{y}')
        frame=ttk.Frame(self,padding=(20,15,20,12))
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
        top=row((0,14))
        ttk.Label(top,text=tr('Player','Плеєр'),style='Brand.TLabel').pack(side='left')
        self.timeline_btn=btn(top,tr('Add timeline','Додати доріжку'),lambda:app.to_player(True),side='right')
        self.history_btn=btn(top,tr('History','Історія'),app.download_history,side='right')
        btn(top,tr('Add files','Додати файли'),self.files,side='right')
        artrow=row()
        self.art=tk.Canvas(artrow,width=112,height=112,bg=ui.TIMELINE,highlightthickness=0)
        self.art.pack(side='left',padx=(0,16))
        info=ttk.Frame(artrow)
        info.pack(side='left',fill='x',expand=True)
        self.state_label=ttk.Label(info,width=1,foreground=ui.ACCENT,font=('Segoe UI Semibold',10))
        self.state_label.pack(fill='x')
        self.song=ttk.Label(info,style='Brand.TLabel',width=1)
        self.song.pack(fill='x',pady=(3,2))
        self.artist=ttk.Label(info,width=1,style='Meta.TLabel')
        self.artist.pack(fill='x')
        self.album=ttk.Label(info,width=1,style='Meta.TLabel')
        self.album.pack(fill='x',pady=(2,0))
        for w in (self.song,self.artist,self.album):
            w.bind('<Configure>',self.labels)
        seek=row((12,6))
        self.elapsed=ttk.Label(seek,text='00:00',style='SmallTime.TLabel')
        self.elapsed.pack(side='left')
        self.length=ttk.Label(seek,text='00:00',style='SmallTime.TLabel')
        self.length.pack(side='right')
        self.seek=Slider(seek,self.seek_to,self.preview)
        self.seek.pack(side='left',fill='x',expand=True,padx=8)
        controls=row((0,10))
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
        queue_bar=row((9,7))
        self.summary=ttk.Label(queue_bar,style='Section.TLabel')
        self.summary.pack(side='left')
        self.repeat=btn(queue_bar,'',player.cycle_repeat,'repeat','right')
        self.shuffle=btn(queue_bar,tr('Shuffle','Перемішати'),player.shuffle,'shuffle','right')
        self.note=ttk.Label(frame,text=player.message,style='Meta.TLabel',width=1)
        self.note.pack(side='bottom',fill='x',pady=(9,0))
        bottom=row((8,0),'bottom')
        self.up=btn(bottom,tr('Move up','Раніше'),lambda:self.move(-1))
        self.down=btn(bottom,tr('Move down','Пізніше'),lambda:self.move(1))
        self.clear=btn(bottom,tr('Clear queue','Очистити чергу'),self.clear_queue,side='right')
        self.remove=btn(bottom,tr('Remove','Вилучити'),self.remove_selected,side='right')
        table=ttk.Frame(frame)
        table.pack(fill='both',expand=True)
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
        ui.bind_title_copy(tree,lambda i:title(player.tracks[int(i)]),player.note,
                           lambda i:player.tracks[int(i)].source_url)
        self.bind('<Escape>',lambda e:player.hide())
        self.bind('<space>',lambda e:player.toggle())
        self.bind('<Left>',lambda e:player.seek(player.offset-5))
        self.bind('<Right>',lambda e:player.seek(player.offset+5))
        self.bind('<Control-Left>',lambda e:player.next_track(-1))
        self.bind('<Control-Right>',lambda e:player.next_track())
        self.render()
        self.refresh()

    def files(self):
        pattern=' '.join('*'+s for s in sorted(AUDIO_SUFFIXES))
        paths=filedialog.askopenfilenames(parent=self,title=tr('Add to player','Додати до плеєра'),
                                          filetypes=[(tr('Audio files','Аудіофайли'),pattern)])
        if paths:self.p.add_files(paths)

    def destroy(self):
        self.art_worker.shutdown(wait=False,cancel_futures=True)
        self.cover_image=None
        self.images=None
        super().destroy()

    def labels(self,event=None):
        from tkinter.font import Font
        c=self.p.current
        texts=(title(c),c.artist,c.album) if c else (
            tr('Queue is empty','Черга порожня'),
            tr('Add files or select tracks in History.','Додай файли або вибери треки в історії.'),'')
        for label,text in zip((self.song,self.artist,self.album),texts):
            width=label.winfo_width()
            clean=' '.join(text.split())[:300]
            if width>8:
                font=ttk.Style(self).lookup(label.cget('style'),'font')
                clean=ui.elide(clean,width-5,Font(self,font=font))
            label.configure(text=clean)

    def cover(self):
        self.art.delete('all')
        self.art_token=token=object()
        self.cover_image=None
        for i,h in enumerate((12,26,42,20,32,52,66,44,26,36,16)):
            x=21+i*7
            self.art.create_line(x,56-h/2,x,56+h/2,width=4,capstyle='round',fill=ui.ACCENT)
        if not self.p.current:return
        path=self.p.current.path
        events=self.p.events
        def read():
            try:image=read_cover(path)
            except Exception:return
            if image is not None:events.put(('cover',token,image))
        if self.art_job:self.art_job.cancel()
        self.art_job=self.art_worker.submit(read)

    def cover_ready(self,token,image):
        if token is not self.art_token:return
        self.cover_image=ImageTk.PhotoImage(image,master=self)
        self.art.delete('all')
        self.art.create_image(0,0,anchor='nw',image=self.cover_image)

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
        self.tree.delete(*self.tree.get_children())
        for i,c in enumerate(self.p.tracks):
            self.tree.insert('','end',iid=str(i),values=(f'{i+1:02}',title(c),c.artist or '—',tc(c.length)))
        self.summary.configure(text=tr('Queue','Черга')+f'  {len(self.p.tracks)}  ·  {tc(sum(c.length for c in self.p.tracks))}')
        for b in (self.prev,self.play,self.next,self.stop,self.clear):
            b.configure(state='normal' if self.p.tracks else 'disabled')
        self.shuffle.configure(state='normal' if len(self.p.tracks)>1 else 'disabled')
        self.active=None
        self.last_state=None
        self.selected()

    def refresh(self):
        p=self.p
        c=p.current
        state=(id(c),bool(p.proc),p.repeat,p.volume,bool(p.app.clips),p.app.busy,bool(p.offset))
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
        if not self.seek.dragging:
            self.elapsed.configure(text=tc(p.offset))
            self.seek.paint(p.offset/c.length if c and c.length else 0)
