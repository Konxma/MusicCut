"""Modal link import. All Tk objects stay on the UI thread."""
import io,json,queue,threading,time,os
import tkinter as tk
from tkinter import ttk, filedialog,messagebox,font
from concurrent.futures import ThreadPoolExecutor
import storage
import ui,preferences as prefs,link_engine as net
from engine import tc,BASE
from preferences import tr

def link_icon(parent):
    return tk.PhotoImage(master=parent,file=str(BASE/('link-'+prefs.theme+'.png')))

class LinkDialog(tk.Toplevel):
    row=60
    def __init__(self,app):
        super().__init__(app)
        self.app=app
        self.withdraw();self.transient(app);self.configure(bg=ui.SURFACE)
        self.title(tr('Import from link','Імпорт за посиланням'))
        ui.dark_title(self)
        w=min(950,self.winfo_screenwidth()-60);h=min(744,self.winfo_screenheight()-85)
        x=max(0,min(app.winfo_rootx()+(app.winfo_width()-w)//2,self.winfo_screenwidth()-w))
        y=max(0,min(app.winfo_rooty()+(app.winfo_height()-h)//2,self.winfo_screenheight()-h-50))
        self.geometry(f'{w}x{h}+{x}+{y}');self.minsize(820,575)
        self.protocol('WM_DELETE_WINDOW',self.close);self.bind('<Escape>',lambda e:self.close())
        self.events=queue.Queue();self.batch=None;self.worker=None;self.ctrl=None;self.closing=False
        self.tracks=[];self.stats={};self.drag=None;self.covers={};self.loading=set();self.art_ctrl=net.Control()
        self.images=ThreadPoolExecutor(max_workers=3,thread_name_prefix='art')
        self.conf=net.ROOT/'link.json'
        try:cfg=json.loads(self.conf.read_text('utf8'))
        except (OSError,ValueError):cfg={}
        if not isinstance(cfg,dict):cfg={}
        self.preferred=net.reusable_template(cfg.get('template'))
        self.shown_name='';self.shown_template='';self.name_tracks=()
        self.current_track=None;self.copied_track=None;self.copy_timer=None;self.url_timer=None
        self.destinations=['timeline','folder','zip','both']
        self.labels=[tr('Timeline','На доріжку'),tr('Folder','У папку'),tr('ZIP archive','ZIP-архів'),tr('Folder + timeline','Папка + доріжка')]
        self.ask=tk.BooleanVar(self,value=bool(cfg.get('ask',False)))
        self.state_text=tk.StringVar();self.summary=tk.StringVar()
        self.active='';self.pending=False;self.ratio=0;self.pos=0;self.tickid=None
        self.normal=font.Font(self,family=ui.FONT,size=10)
        self.bold=font.Font(self,family='Segoe UI Semibold',size=11)
        style=ttk.Style(self)
        style.configure('Link.TButton',padding=(8,5),font=(ui.FONT,10))
        style.configure('Link.Horizontal.TProgressbar',background=ui.ACCENT,troughcolor=ui.RAISED,bordercolor=ui.RAISED,lightcolor=ui.ACCENT,darkcolor=ui.ACCENT)
        style.configure('Link.TCombobox',padding=6,arrowcolor=ui.INK,foreground=ui.INK,background=ui.RAISED,bordercolor=ui.LINE)
        fields=[('disabled',ui.RAISED),('readonly',ui.RAISED)]
        text_colors=[('disabled',ui.SECONDARY),('readonly',ui.INK)]
        style.configure('Link.TCombobox',fieldbackground=ui.RAISED)
        style.map('Link.TCombobox',fieldbackground=fields,background=fields,foreground=text_colors,
                  arrowcolor=text_colors,selectbackground=fields,selectforeground=text_colors,
                  lightcolor=fields,darkcolor=fields,bordercolor=[('disabled',ui.LINE)])
        self.option_add('*TCombobox*Listbox.background',ui.SURFACE)
        self.option_add('*TCombobox*Listbox.foreground',ui.INK)
        self.option_add('*TCombobox*Listbox.selectBackground',ui.SELECTED)
        self.option_add('*TCombobox*Listbox.selectForeground',ui.INK)
        root=ttk.Frame(self,padding=(22,15));root.pack(fill='both',expand=True)
        def line(parent=root,pad=0):
            f=ttk.Frame(parent);f.pack(fill='x',pady=pad);return f
        def button(f,title,action,side='left',primary=False):
            b=ui.button(f,title,action,'Primary.TButton' if primary else 'Link.TButton')
            b.pack(side=side,padx=(4,0));return b
        hdr=line()
        ttk.Label(hdr,text=self.title(),style='Brand.TLabel').pack(side='left')
        self.updater=button(hdr,tr('Update yt-dlp','Оновити yt-dlp'),self.update_tool,'right')
        self.history_btn=button(hdr,tr('Download history','Історія завантажень'),self.history,'right')
        inp=line(pad=(10,8))
        self.go=button(inp,tr('Analyze','Аналізувати'),self.analyze,'right',True)
        self.paste_btn=button(inp,tr('Paste','Вставити'),self.paste_url,'right')
        self.url_btn=button(inp,tr('Copy link','Копіювати посилання'),self.copy_url,'right')
        self.url_value=tk.StringVar(self)
        self.entry=ttk.Entry(inp,font=(ui.FONT,11),textvariable=self.url_value);self.entry.pack(side='left',fill='x',expand=True,padx=(0,5))
        self.url_value.trace_add('write',self.url_changed)
        self.url_changed()
        self.entry.bind('<KeyRelease>',self.invalidate)
        self.entry.bind('<<Paste>>',lambda e:self.after_idle(self.invalidate))
        self.entry.bind('<<Cut>>',lambda e:self.after_idle(self.invalidate))
        self.entry.bind('<Return>',lambda e:self.analyze())
        self.entry.bind('<Button-3>',self.paste_url)
        self.entry.bind('<Control-KeyPress>',self.control_key)
        self.entry.bind('<<Paste>>',self.paste_url)
        self.notice=ttk.Label(root,style='Meta.TLabel',anchor='w')
        self.notice.pack(fill='x')
        self.notice.configure(text='YouTube · YouTube Music · SoundCloud · TikTok · Spotify → YouTube')
        foot=ttk.Frame(root);foot.pack(side='bottom',fill='x')
        action=ttk.Frame(foot);action.pack(side='bottom',fill='x',pady=(11,0))
        self.start=button(action,tr('Download','Завантажити'),self.begin,'right',True)
        self.cancel=button(action,tr('Close','Закрити'),self.cancel_click,'right')
        self.pause=button(action,tr('Pause','Пауза'),self.pause_click,'right')
        self.details=button(action,tr('Details','Деталі'),self.show_errors,'right')
        ttk.Label(action,textvariable=self.state_text,style='Meta.TLabel',anchor='w').pack(side='left',fill='x',expand=True)
        self.bar=ttk.Progressbar(foot,style='Link.Horizontal.TProgressbar',maximum=100)
        self.bar.pack(side='bottom',fill='x',pady=(10,0))
        loc=line(foot,(7,0))
        self.location_btn=button(loc,tr('Save location','Папка збереження'),lambda:storage.settings(self))
        style.configure('Save.TCheckbutton',background=ui.SURFACE,foreground=ui.INK,indicatorbackground=ui.RAISED,indicatorforeground=ui.INK,padding=5)
        style.map('Save.TCheckbutton',background=[('disabled',ui.SURFACE),('active',ui.RAISED)],foreground=[('disabled',ui.SECONDARY)],indicatorbackground=[('selected',ui.ACCENT),('disabled',ui.RAISED),('!disabled',ui.RAISED)],indicatorforeground=[('selected',ui.SURFACE)])
        self.ask_btn=ttk.Checkbutton(loc,text=tr('Ask each time','Запитувати щоразу'),variable=self.ask,command=self.location,style='Save.TCheckbutton')
        self.ask_btn.pack(side='right',padx=5)
        self.location_text=ttk.Label(loc,style='Meta.TLabel',anchor='w')
        self.location_text.pack(side='left',fill='x',expand=True,padx=10)
        grid=line(foot,(6,4))
        def choice(i,title,values,width,default):
            cell=ttk.Frame(grid);cell.grid(row=0,column=i,sticky='ew',padx=(0,12) if i!=3 else 0)
            label=ttk.Label(cell,text=title,style='Meta.TLabel',anchor='w')
            label.pack(fill='x',pady=(0,4))
            if values:
                box=ttk.Combobox(cell,values=values,state='readonly',width=width,style='Link.TCombobox')
                box.current(values.index(default) if default in values else 0)
                box.bind('<MouseWheel>',lambda e:'break')
            else:
                self.name_label=label
                self.name_label.configure(width=1)
                self.name_value=tk.StringVar(self)
                self.auto_btn=ui.button(cell,tr('Auto','Авто'),self.reset_name,'Link.TButton',width=-1)
                self.auto_btn.pack(side='right',padx=(5,0))
                box=ttk.Entry(cell,width=width,font=(ui.FONT,10),textvariable=self.name_value)
            box.pack(fill='x');return box
        grid.columnconfigure(2,weight=1)
        self.fmt=choice(0,tr('Audio format','Формат аудіо'),net.FORMATS,15,cfg.get('fmt'))
        self.target=choice(1,tr('Destination','Куди зберегти'),self.labels,18,self.labels[self.destinations.index(cfg['target'])] if cfg.get('target') in self.destinations else self.labels[0])
        self.pattern=choice(2,tr('File name','Назва файлу'),None,16,'')
        self.name_value.trace_add('write',self.preview_name)
        self.pattern.bind('<Configure>',self.preview_name)
        self.parallel=choice(3,tr('Parallel','Одночасно'),['1','2','3'],7,cfg.get('jobs','3'))
        self.hint=ttk.Label(foot,style='Meta.TLabel');self.hint.pack(fill='x')
        self.fmt.bind('<<ComboboxSelected>>',self.help);self.help()
        self.pattern.bind('<FocusIn>',lambda e:self.hint.configure(text='{num}   {title}   {artist}   {album}   {year}'))
        self.pattern.bind('<FocusOut>',self.help)
        sel=line(pad=(10,6))
        ttk.Label(sel,textvariable=self.summary,style='Section.TLabel').pack(side='left')
        self.album=ttk.Label(sel,style='Section.TLabel',anchor='w')
        self.none=button(sel,tr('Clear selection','Зняти виділення'),lambda:self.select(False),'right')
        self.all=button(sel,tr('Select all','Вибрати все'),lambda:self.select(True),'right')
        self.album.pack(side='left',padx=(18,4),fill='x',expand=True)
        self.panel=ttk.Frame(root);self.panel.pack(fill='both',expand=True)
        self.cv=tk.Canvas(self.panel,bg=ui.BG,highlightthickness=1,highlightbackground=ui.LINE,yscrollincrement=15,takefocus=True)
        self.scroll=ttk.Scrollbar(self.panel,orient='vertical',command=self.yview)
        self.scroll.pack(side='right',fill='y');self.cv.pack(fill='both',expand=True)
        self.cv.configure(yscrollcommand=self.scroll.set)
        for key,callback in [('<Configure>',self.paint),('<Button-1>',self.press),('<B1-Motion>',self.motion),('<ButtonRelease-1>',self.release),('<MouseWheel>',self.wheel)]:
            self.cv.bind(key,callback)
        self.cv.bind('<Control-a>',lambda e:self.select(True))
        self.cv.bind('<Control-KeyPress>',lambda e:self.copy_current(link=bool(e.state&1)) if ui.copy_key(e) else None)
        self.cv.bind('<<Copy>>',lambda e:self.copy_current())
        self.cv.bind('<Up>',lambda e:self.step_row(-1))
        self.cv.bind('<Down>',lambda e:self.step_row(1))
        self.cv.bind('<Motion>',self.hover)
        self.cv.hover_space=self.row_space
        self.cv.bind('<FocusOut>',self.paint)
        self.cv.bind('<FocusIn>',self.paint)
        self.menu=tk.Menu(self.cv,tearoff=False,bg=ui.SURFACE,fg=ui.INK,activebackground=ui.SELECTED,activeforeground=ui.INK)
        self.menu.add_command(label=tr('Copy title','Копіювати назву'),accelerator='Ctrl+C',command=self.copy_current)
        self.menu.add_command(label=tr('Copy link','Копіювати посилання'),accelerator='Ctrl+Shift+C',command=lambda:self.copy_current(True))
        self.menu.add_separator()
        self.menu.add_command(label=tr('Change cover…','Змінити обкладинку…'),command=self.choose_picture)
        self.menu.add_command(label=tr('Set cover for selected tracks…','Обкладинка для вибраних треків…'),command=lambda:self.choose_picture(True))
        self.menu.add_command(label=tr('Restore original cover','Повернути початкову обкладинку'),command=self.reset_picture)
        self.picture_job=False
        self.cv.bind('<Button-3>',self.popup)
        self.target.bind('<<ComboboxSelected>>',self.location)
        self.controls=[self.ask_btn,self.location_btn,self.history_btn,self.paste_btn,self.entry,self.go,self.updater,self.all,self.none,self.fmt,self.pattern,self.auto_btn,self.parallel,self.target]
        self.reset_controls();self.deiconify();self.grab_set();self.entry.focus_set()
        self.tickid=self.after(50,self.tick)
    def show_saved_name(self,template,tracks):
        # Render the actual name for a single song. Keep the unexpanded template
        # separately so braces in track metadata can never become format fields.
        self.name_tracks=tuple(tracks)
        self.shown_template=template
        self.shown_name=net.stem(template,1,tracks[0]) if len(tracks)==1 else template
        self.name_value.set(self.shown_name)
        self.pattern.xview_moveto(0)
    def name_template(self):
        value=self.name_value.get()
        if value==self.shown_name and self.shown_template:return self.shown_template
        return value.strip() or net.auto_template(self.name_tracks,self.preferred)
    def sync_name(self,chosen,force=False):
        if self.batch or self.active:return
        self.auto_btn.configure(state='normal' if chosen else 'disabled')
        if not force and tuple(chosen)==self.name_tracks:return
        edit=self.name_value.get()
        if not force and chosen and edit!=self.shown_name and net.reusable_template(edit):
            self.name_tracks=tuple(chosen)
            self.preview_name()
            return
        self.show_saved_name(net.auto_template(chosen,self.preferred) if chosen else '',chosen)
    def reset_name(self):
        self.preferred=''
        self.sync_name([t for t in self.tracks if t.chosen and not t.reason],True)
    def preview_name(self,*_):
        label=tr('File name','Назва файлу')
        if len(self.name_tracks)>1:
            try:
                example=net.stem(self.name_template(),1,self.name_tracks[0])
                label=ui.elide(label+'  ·  '+example,max(155,self.name_label.winfo_width()-5),self.normal)
            except ValueError:pass
        self.name_label.configure(text=label)
    def location(self,event=None):
        if self.batch:folder=self.batch.dest
        elif self.ask.get():
            self.location_text.configure(text=tr('Choose when downloading','Вибір папки під час завантаження'));return
        else:
            chosen=[t for t in self.tracks if t.chosen]
            folder=net.default_dest(chosen,self.destinations[self.target.current()]) if chosen else storage.root()/'Downloads'
        path=str(folder)
        width=max(260,self.winfo_width()-415)
        if self.normal.measure(path)>width:path='…'+path[-max(25,width//9):]
        self.location_text.configure(text=path)
    def history(self):
        if self.active or self.batch:return
        from download_history import History
        self.history_dialog=History(self)
    def help(self,e=None):
        msg=tr('Original copies the audio stream without re-encoding.','Original зберігає аудіопотік без перекодування.') if self.fmt.current()==0 else tr('FLAC and WAV cannot restore detail lost in the source.','FLAC і WAV не відновлюють якість, втрачену під час стиснення.') if self.fmt.get() in ('FLAC','WAV') else tr('Conversion may reduce quality. Choose Original to avoid re-encoding.','Конвертація може знизити якість. Для копіювання вибери Original.')
        self.hint.configure(text=msg)
    def reset_controls(self):
        for w in self.controls:w.configure(state='readonly' if isinstance(w,ttk.Combobox) else 'normal')
        self.pause.pack_forget();self.details.pack_forget()
        self.start.configure(text=tr('Download','Завантажити'))
        self.cancel.configure(text=tr('Close','Закрити'),state='normal')
        self.active='';self.count()
    def count(self):
        self.location()
        title=(self.tracks[0].collection or self.tracks[0].album) if self.tracks else ''
        self.album.configure(text=ui.elide(title,max(130,self.winfo_width()-630),self.bold))
        chosen=[t for t in self.tracks if t.chosen]
        self.sync_name(chosen)
        if self.current_track not in self.tracks:self.current_track=chosen[0] if chosen else None
        duration=tc(sum(t.duration for t in chosen))
        if any(not t.duration for t in chosen):duration+=' + ?'
        self.summary.set(tr('Selected','Вибрано')+f'  {len(chosen)} / {len(self.tracks)}   ·   '+duration)
        if not self.active:self.start.configure(state='normal' if chosen else 'disabled')
    def select(self,on):
        if self.active or self.batch:return
        for t in self.tracks:t.chosen=on and not t.reason
        self.count();self.paint()
    def yview(self,*args):
        self.cv.yview(*args);self.paint()
    def wheel(self,e):
        self.yview('scroll',-int(e.delta/120)*4,'units');return 'break'
    def index(self,e):return int(self.cv.canvasy(e.y)//self.row)
    def copy_bounds(self):
        right=self.cv.winfo_width()-(266 if self.batch else 164)
        width=max(self.normal.measure(t) for t in (tr('Copy title','Копіювати назву'),tr('Copy link','Копіювати посилання')))
        return right-width-14,right+8
    def over_copy(self,e):
        left,right=self.copy_bounds()
        i=self.index(e)
        return left<=e.x<=right and 0<=i<len(self.tracks)
    def hover(self,e):
        if not 0<=self.index(e)<len(self.tracks):cursor='arrow'
        elif self.over_copy(e) or (not self.batch and (e.x<48 or 87<=e.x<=129)):cursor='hand2'
        else:cursor='arrow' if self.batch else 'fleur'
        self.cv.configure(cursor=cursor)
    def popup(self,e):
        i=self.index(e)
        if not 0<=i<len(self.tracks):return
        self.current_track=self.tracks[i];self.cv.focus_set();self.paint()
        editable=not (self.batch or self.active or self.picture_job)
        for idx,enabled in ((3,True),(4,any(t.chosen for t in self.tracks)),(5,self.current_track.custom_picture)):
            self.menu.entryconfigure(idx,state='normal' if editable and enabled else 'disabled')
        self.menu.tk_popup(e.x_root,e.y_root)
        return 'break'
    def reset_picture(self):
        if self.current_track and not (self.active or self.batch or self.picture_job):
            self.current_track.custom_picture=''
            self.paint()
    def choose_picture(self,group=False):
        if self.active or self.batch or self.picture_job:return
        tracks=[t for t in self.tracks if t.chosen and not t.reason] if group else [self.current_track]
        if not tracks or tracks[0] is None:return
        name=filedialog.askopenfilename(parent=self,title=tr('Choose a cover','Вибери обкладинку'),
                                       filetypes=[('JPG, PNG, WebP','*.jpg *.jpeg *.png *.webp')])
        if not name:return
        self.picture_job=True
        self.start.configure(state='disabled')
        self.state_text.set(tr('Reading cover…','Читаю обкладинку…'))
        events=self.events
        def prepare():
            try:
                from pathlib import Path
                from player_art import bounded_read,jpeg,decode
                data=jpeg(bounded_read(Path(name)))
                icon=io.BytesIO()
                from PIL import ImageOps
                ImageOps.pad(decode(data,42),(42,42)).save(icon,'PNG')
                events.put(('custom',tracks,net.store_picture(data),icon.getvalue(),''))
            except Exception as exc:events.put(('custom',tracks,None,None,str(exc)))
        self.images.submit(prepare)
    def step_row(self,step):
        if not self.tracks or self.drag:return 'break'
        i=self.tracks.index(self.current_track)+step if self.current_track in self.tracks else 0
        i=min(max(i,0),len(self.tracks)-1);self.current_track=self.tracks[i]
        top=self.cv.canvasy(0);h=self.cv.winfo_height()
        if i*self.row<top or (i+1)*self.row>top+h:
            self.cv.yview_moveto(max(0,(i-2)/len(self.tracks)))
        self.paint();return 'break'
    def url_changed(self,*args):
        self.url_btn.configure(text=tr('Copy link','Копіювати посилання'),state='normal' if net.share_url(self.url_value.get()) else 'disabled')
    def copy_url(self):
        def feedback(msg):
            if self.url_timer:self.after_cancel(self.url_timer)
            self.url_btn.configure(text=msg)
            self.url_timer=self.after(1600,self.url_changed)
        return ui.copy_links(self,[net.share_url(self.entry.get())],feedback)
    def copy_current(self,link=False):
        if self.current_track not in self.tracks:return 'break'
        def feedback(message):
            if self.copy_timer:self.after_cancel(self.copy_timer)
            self.copied_track=self.current_track
            self.copied_link=link
            self.copy_message=message
            self.copy_timer=self.after(1600,self.clear_copy)
            self.paint()
        if link:
            return ui.copy_links(self,[net.track_url(vars(self.current_track),self.entry.get())],feedback)
        return ui.copy_titles(self,[self.current_track.title],feedback)
    def clear_copy(self):
        self.copied_track=None;self.copy_timer=None;self.paint()
    def manual_source(self,i):
        t=self.tracks[i]
        win=tk.Toplevel(self)
        win.transient(self);ui.dark_title(win)
        win.title(tr('Choose audio source','Вибрати джерело аудіо'))
        box=ttk.Frame(win,padding=18);box.pack()
        ttk.Label(box,text=f'{i+1:02d} · {t.artist} — {t.title}',wraplength=480,font=self.bold).pack(anchor='w')
        ttk.Label(box,text=self.batch.errors[i+1][:300],wraplength=480,style='Meta.TLabel').pack(anchor='w',pady=8)
        ttk.Label(box,text=tr('YouTube video URL · leave blank for automatic matching','Посилання на відео YouTube · порожнє поле для автопошуку')).pack(anchor='w')
        field=ttk.Entry(box,width=64);field.pack(fill='x',pady=8);field.insert(0,t.link)
        def close():
            win.destroy()
            if self.winfo_exists():self.grab_set()
        def save():
            previous=t.link
            try:
                url=field.get().strip()
                t.link=net.single_source(url) if url else ''
                self.batch.save()
            except (OSError,ValueError) as error:
                t.link=previous
                messagebox.showerror(win.title(),str(error),parent=win);return
            self.stats[i+1]=(tr('Manual link','Вручну') if t.link else tr('Auto','Автопошук'),0,0,0)
            close();self.paint()
        ui.button(box,tr('Save','Зберегти'),save,'Primary.TButton').pack(side='right')
        ui.button(box,tr('Cancel','Скасувати'),close).pack(side='right',padx=6)
        win.protocol('WM_DELETE_WINDOW',close);win.bind('<Escape>',lambda e:close())
        win.bind('<Return>',lambda e:save());win.grab_set();field.focus_set()
    def row_space(self,x,y):
        from types import SimpleNamespace
        event=SimpleNamespace(x=x,y=y)
        if not self.over_copy(event):event.x=12
        self.press(event)
    def press(self,e):
        i=self.index(e)
        if not 0<=i<len(self.tracks):return
        self.cv.focus_set();self.current_track=self.tracks[i];self.paint()
        if self.over_copy(e):
            wants_link=self.cv.canvasy(e.y)%self.row>=30 and bool(net.track_url(vars(self.current_track),self.entry.get()))
            return self.copy_current(wants_link)
        if self.batch:
            if not self.active and self.tracks[i].spotify and i+1 in self.batch.errors:return self.manual_source(i)
            if i+1 in self.batch.errors:messagebox.showwarning(self.tracks[i].title,self.batch.errors[i+1],parent=self)
            return
        if self.active:return
        if e.x<48:
            t=self.tracks[i]
            if not t.reason:t.chosen=not t.chosen
            self.count();self.paint()
        else:
            self.picture_press=87<=e.x<=129
            self.drag=(i,i,e.y)
    def motion(self,e):
        if not self.drag:return
        self.drag=(self.drag[0],max(0,min(len(self.tracks)-1,self.index(e))),e.y);self.paint()
    def release(self,e):
        if not self.drag:return
        i,j,_=self.drag;self.drag=None
        if i==j and getattr(self,'picture_press',False) and e and 87<=e.x<=129:
            self.choose_picture();return
        self.tracks.insert(j,self.tracks.pop(i));self.count();self.paint()
    def thumbnail(self,url):
        if not url or url in self.loading or self.closing:return
        self.loading.add(url)
        def read():
            try:
                data=net.artwork(url,self.art_ctrl)
                if data:
                    from PIL import Image,ImageOps
                    im=ImageOps.fit(Image.open(io.BytesIO(data)),(42,42))
                    out=io.BytesIO();im.save(out,'PNG');self.events.put(('image',url,out.getvalue()))
            except Exception:pass
        self.images.submit(read)
    def paint(self,event=None):
        c=self.cv;w=c.winfo_width();h=c.winfo_height()
        c.delete('all');c.configure(scrollregion=(0,0,max(1,w-3),max(h-2,len(self.tracks)*self.row)))
        if not self.tracks:
            c.create_text(w/2,h/2-12,text=tr('Paste a link to preview tracks','Встав посилання для перегляду треків'),font=self.bold,fill=ui.INK)
            c.create_text(w/2,h/2+15,text=tr('Video, album or playlist · up to 500 tracks','Відео, альбом або плейлист · до 500 треків'),font=self.normal,fill=ui.SECONDARY);return
        first=max(0,int(c.canvasy(0)//self.row))
        for i in range(first,min(len(self.tracks),first+h//self.row+3)):
            t=self.tracks[i];y=i*self.row;mid=y+30
            focused=t is self.current_track and self.focus_get()==c
            c.create_rectangle(0,y,w,y+60,fill=ui.SELECTED if self.drag and self.drag[1]==i else ui.RAISED if focused and not self.drag else ui.SURFACE,outline='')
            c.create_line(0,y+59,w,y+59,fill=ui.LINE)
            if not self.batch:
                c.create_rectangle(14,mid-8,30,mid+8,fill=ui.ACCENT if t.chosen else ui.BG,outline=ui.ACCENT if t.chosen else ui.MUTED)
                if t.chosen:c.create_line(17,mid,21,mid+4,28,mid-4,fill=ui.SURFACE,width=2)
            c.create_text(60,mid,text=f'{i+1:02d}',fill=ui.SECONDARY,font=(ui.MONO,10))
            if t.custom_picture in self.covers:c.create_image(108,mid,image=self.covers[t.custom_picture])
            elif t.cover in self.covers:c.create_image(108,mid,image=self.covers[t.cover])
            else:
                c.create_rectangle(87,y+9,129,y+51,fill=ui.RAISED,outline='')
                for j,n in enumerate([4,9,13,8,5]):c.create_line(98+5*j,mid-n,98+5*j,mid+n,fill=ui.ACCENT,width=2)
                self.thumbnail(t.cover)
            left,right=self.copy_bounds()
            room=max(70,left-150)
            c.create_text(142,y+19,anchor='w',text=ui.elide(t.title,room,self.bold),font=self.bold,fill=ui.INK)
            c.create_text(142,y+40,anchor='w',text=ui.elide(t.artist or '—',room,self.normal),font=self.normal,fill=ui.SECONDARY)
            copy=self.copy_message if t is self.copied_track and not self.copied_link else tr('Copy title','Копіювати назву')
            link=net.track_url(vars(t),self.entry.get())
            c.create_text(right-8,y+19 if link else mid,anchor='e',text=ui.elide(copy,right-left-5,self.normal),font=self.normal,fill=ui.ACCENT)
            if link:
                label=self.copy_message if t is self.copied_track and self.copied_link else tr('Copy link','Копіювати посилання')
                c.create_text(right-8,y+41,anchor='e',text=ui.elide(label,right-left-5,self.normal),font=self.normal,fill=ui.ACCENT)
            c.create_text(w-15,mid,anchor='e',text=tc(t.duration) if t.duration else '—',font=(ui.MONO,11),fill=ui.SECONDARY)
            if self.batch:
                status,f,speed,eta=self.stats.get(i+1,(tr('Queued','У черзі'),0,0,0))
                if self.batch.ctrl.paused.is_set() and f<1 and i+1 not in self.batch.errors:status=tr('Paused','Пауза')
                c.create_text(w-94,y+21,text=status+(f'  {f:.0%}' if f else ''),anchor='e',font=self.normal,fill=ui.INK)
                c.create_line(w-246,y+40,w-94,y+40,fill=ui.LINE,width=4)
                if f:c.create_line(w-246,y+40,w-246+152*f,y+40,fill=ui.ACCENT,width=4)
            else:
                if t.reason:c.create_text(w-84,mid,text=ui.elide(t.reason,75,self.normal),anchor='e',font=self.normal,fill=ui.MUTED)
                else:
                    for dy in (-4,0,4):c.create_line(w-104,mid+dy,w-91,mid+dy,fill=ui.MUTED)


    def launch(self,mode,fn,ctrl):
        self.active=mode;self.ctrl=ctrl
        self.location()
        for w in self.controls:w.configure(state='disabled')
        self.start.configure(state='disabled');self.cancel.configure(text=tr('Save for later','Зберегти на потім') if mode=='download' else tr('Cancel','Скасувати'),state='normal')
        self.details.pack_forget()
        self.started=time.monotonic();self.ratio=0;self.bar['value']=0
        if mode=='download':
            self.pause.configure(state='normal',text=tr('Pause','Пауза'))
            self.pause.pack(side='right',before=self.cancel,padx=4)
            self.state_text.set(tr('Preparing…','Підготовка…'))
        else:
            self.bar.configure(mode='indeterminate');self.bar.start(14)
            self.state_text.set(tr('Checking link…','Перевірка посилання…') if mode=='scan' else tr('Updating yt-dlp…','Оновлення yt-dlp…') if mode=='update' else tr('Saving ZIP…','Збереження ZIP…'))
        def background():
            try:result=fn();error=''
            except net.Stop:result=None;error='cancel'
            except Exception as exc:result=None;error=str(exc) or type(exc).__name__
            self.events.put(('end',mode,result,error))
        self.worker=threading.Thread(target=background,daemon=True);self.worker.start()

    def control_key(self,event):
        # Windows virtual key codes are independent of the active keyboard layout.
        if event.keycode==86 or event.keysym.lower()=='v':return self.paste_url()
        if ui.copy_key(event) and not self.entry.selection_present():return self.copy_url()
        if event.keycode==65:
            self.entry.selection_range(0,'end')
            return 'break'

    def paste_url(self,event=None):
        if self.active or self.batch:return 'break'
        try:value=self.clipboard_get().strip()
        except tk.TclError:value=''
        if value:
            self.entry.delete(0,'end');self.entry.insert(0,value)
            self.entry.focus_set();self.invalidate()
        else:self.notice.configure(text=tr('Copy a link first.','Спочатку скопіюй посилання.'))
        return 'break'

    def invalidate(self,event=None):
        if not self.active and not self.batch and self.tracks and self.entry.get()!=getattr(self,'scanned',''):
            self.tracks=[];self.count();self.paint()

    def analyze(self):
        if self.active or self.batch:return
        url=self.entry.get()
        try:net.parse_link(url)
        except ValueError as exc:self.notice.configure(text=str(exc));return
        self.scanned=url;self.tracks=[];self.count();self.paint()
        ctrl=net.Control()
        self.launch('scan',lambda:net.analyse(url,self.app.bin,ctrl),ctrl)
    def update_tool(self):
        if self.active or self.batch:return
        ctrl=net.Control()
        self.launch('update',lambda:net.update(ctrl),ctrl)
    def begin(self):
        if self.active or self.picture_job:return
        if self.batch:
            if self.batch.errors:
                for n in self.batch.errors:self.stats.pop(n,None)
                self.run_batch()
            else:self.complete()
            return
        chosen=[t for t in self.tracks if t.chosen and not t.reason]
        if not chosen:return
        template=self.name_template()
        try:net.stem(template,1,chosen[0])
        except Exception as exc:messagebox.showerror(self.title(),str(exc),parent=self);return
        target=self.destinations[self.target.current()];dest=None
        if self.ask.get():
            options={'parent':self,'initialdir':storage.initial(self,'Downloads')}
            if target=='zip':
                dest=filedialog.asksaveasfilename(**options,defaultextension='.zip',initialfile=net.album_name(chosen)+'.zip',filetypes=[('ZIP','*.zip')])
                if dest and not dest.lower().endswith('.zip'):dest+='.zip'
            else:dest=filedialog.askdirectory(**options)
            if not dest:return
        try:
            if not dest:
                dest=net.default_dest(chosen,target)
                storage.ensure(dest.parent if target=='zip' else dest)
            self.conf.parent.mkdir(parents=True,exist_ok=True)
            if self.name_value.get()!=self.shown_name:
                self.preferred=net.reusable_template(template)
            self.conf.write_text(json.dumps(dict(target=target,ask=self.ask.get(),template=self.preferred,jobs=self.parallel.get(),fmt=self.fmt.get())),'utf8')
            self.batch=net.Batch(chosen,self.app.bin,self.fmt.get(),target,dest,self.parallel.get(),template,self.entry.get())
        except Exception as exc:messagebox.showerror(self.title(),str(exc),parent=self);return
        self.previous=self.tracks;self.tracks=chosen;self.stats={};self.cv.yview_moveto(0);self.count()
        self.run_batch()
    def run_batch(self):
        batch=self.batch
        batch.ctrl.art_cache=self.art_ctrl.art_cache
        self.notice.configure(text=tr('Progress is saved automatically. Resume from Download history.','Прогрес зберігається автоматично. Продовжити можна в історії завантажень.'))
        self.launch('download',lambda:batch.run(lambda *args:self.events.put(('progress',*args))),batch.ctrl)
        self.paint()
    def pause_click(self):
        if self.active!='download':return
        if self.ctrl.paused.is_set():
            self.ctrl.paused.clear();self.pause.configure(text=tr('Pause','Пауза'))
        else:
            self.ctrl.pause();self.pause.configure(text=tr('Resume','Продовжити'))
            self.state_text.set(tr('Paused · some streams restart','Пауза · деякі потоки почнуться заново'))
        self.paint()
    def cancel_click(self):
        if not self.active:
            if self.batch and self.batch.results:self.complete()
            else:self.close()
            return
        self.ctrl.cancel();self.pause.configure(state='disabled');self.cancel.configure(state='disabled')
        self.state_text.set(tr('Canceling…','Скасування…'))
    def show_errors(self):
        if not self.batch:return
        errors=list(self.batch.errors.items())
        msg='\n\n'.join(f'{i:02d} · {self.tracks[i-1].title}\n{error[:300]}' for i,error in errors[:4])
        messagebox.showwarning(tr('Failed tracks','Помилки завантаження')+f' ({len(errors)})',msg,parent=self)
    def tick(self):
        self.tickid=None;dirty=False
        for _ in range(200):
            try:event=self.events.get_nowait()
            except queue.Empty:break
            if event[0]=='custom':
                self.picture_job=False
                _,tracks,digest,preview,error=event
                if digest:
                    self.covers[digest]=tk.PhotoImage(master=self,data=preview)
                    for t in tracks:t.custom_picture=digest
                if not self.active:
                    self.state_text.set(error or tr('Cover selected','Обкладинку вибрано'))
                    self.count()
                dirty=True
            elif event[0]=='image':
                self.covers[event[1]]=tk.PhotoImage(master=self,data=event[2]);dirty=True
            elif event[0]=='progress':
                self.stats[event[1]]=event[2:];dirty=True
            else:
                self.ended(*event[1:])
                if not self.winfo_exists():return
                dirty=True
        if self.drag:
            i,j,y=self.drag
            dy=-1 if y<14 else 1 if y>self.cv.winfo_height()-14 else 0
            if dy:
                self.cv.yview_scroll(dy,'units')
                self.drag=i,max(0,min(len(self.tracks)-1,int(self.cv.canvasy(y)//self.row))),y;dirty=True
        if self.active=='download' and not self.ctrl.paused.is_set() and not self.ctrl.stop.is_set():
            total=len(self.tracks);done=len(self.batch.results)
            fraction=sum(s[1] for s in self.stats.values())/max(1,total)
            self.ratio+=.24*(fraction-self.ratio);self.bar['value']=self.ratio*100
            speed=sum(s[2] for s in self.stats.values())
            remaining=max(0,total-done-len(self.batch.errors))
            eta=max((s[3] for s in self.stats.values()),default=0)
            if done:eta=max(eta,(time.monotonic()-self.started)*remaining/done)
            rate=f'{speed/1048576:.2f} MB/s' if speed else '—'
            self.state_text.set(f'{done}/{total}  ·  {fraction:.0%}  ·  {rate}  ·  '+tr('Left ','Залишилось ')+(tc(eta) if eta else '—'))
        if dirty:self.paint()
        self.tickid=self.after(55,self.tick)
    def ended(self,mode,result,error):
        self.worker=None;self.active='';self.bar.stop();self.bar.configure(mode='determinate',value=0)
        self.pause.pack_forget();self.cancel.configure(state='normal')
        if self.closing:
            # A download may have finished between the final progress event and closing the dialog.
            b=self.batch
            if mode=='download' and b and b.target in ('timeline','both') and len(b.results)==len(b.tracks):
                self.complete();return
            self.dispose();return
        if error or self.ctrl.stop.is_set():
            if self.batch:
                self.batch.cleanup();self.batch=None;self.tracks=self.previous;self.stats={}
            self.reset_controls()
            if error=='cancel' or self.ctrl.stop.is_set() and not error:
                self.state_text.set(tr('Saved in history','Чергу збережено в історії') if mode in ('download','zip') else tr('Canceled','Скасовано'));return
            self.state_text.set(tr('Try again','Спробуй ще раз'))
            if mode=='scan':
                self.notice.configure(text=' '.join(error.split())[-105:])
                return
            messagebox.showerror(self.title(),error,parent=self);return
        if mode=='scan':
            self.tracks=result;self.cv.yview_moveto(0)
            self.notice.configure(text=tr('Spotify metadata · audio from YouTube matches, which may differ. Public items only.','Список Spotify · Аудіо з YouTube може відрізнятися. Лише публічно доступні треки.') if result[0].spotify else tr('Drag rows to reorder. Check the tracks you have permission to download.','Перетягни рядки для зміни порядку. Вибери треки, які маєш право завантажити.'))
            self.reset_controls();self.state_text.set('')
        elif mode=='update':
            self.reset_controls();self.state_text.set('yt-dlp '+result)
        elif mode=='download' and self.batch.errors:
            if any(t.spotify for t in self.tracks):
                self.notice.configure(text=tr('Click a failed track to specify a YouTube video, then retry failed tracks.','Натисни на трек із помилкою, щоб указати відео YouTube, потім натисни «Повторити невдалі».'))
            self.state_text.set(tr('Failed','Помилки')+f': {len(self.batch.errors)} / {len(self.tracks)}')
            self.start.configure(text=tr('Retry failed','Повторити невдалі'),state='normal')
            self.details.pack(side='right',before=self.cancel,padx=4)
            self.cancel.configure(text=tr('Finish','Завершити') if self.batch.results else tr('Close','Закрити'))
            self.bar['value']=100*len(self.batch.results)/len(self.tracks)
        else:self.complete()
    def complete(self):
        b=self.batch
        if b.target=='zip' and not b.zipfile and b.results:
            self.launch('zip',b.archive,b.ctrl);return
        self.bar['value']=100
        paths=b.paths();timeline=b.target in ('timeline','both')
        note=str(b.zipfile or b.dest)
        self.dispose(accepted=True)
        if timeline and paths:
            origins=[(net.track_url(vars(b.tracks[i-1]),b.url),f'{b.uid}:{i}') for i in sorted(b.results)]
            if getattr(self.app,'quit_after_links',False):self.app.checkpoint_import(paths,origins)
            else:self.app.import_paths([(p,None) for p in paths],origins=origins)
        if not timeline:self.app.status.set(tr('Saved','Збережено')+f': {len(paths)} · {note}')
    def close(self):
        self.closing=True
        if self.active:self.cancel_click()
        else:self.dispose()
    def dispose(self,accepted=False):
        self.closing=True;self.art_ctrl.cancel();self.images.shutdown(wait=False,cancel_futures=True)
        if self.tickid:self.after_cancel(self.tickid)
        if self.copy_timer:self.after_cancel(self.copy_timer)
        if self.url_timer:self.after_cancel(self.url_timer)
        if self.batch:self.batch.cleanup()
        self.app.link_window=None;self.grab_release();self.destroy()
        if getattr(self.app,'quit_after_links',False):self.app.after_idle(self.app.close)

