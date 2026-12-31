"""Download history, file selection and recovery."""
import os, time, shutil, threading, queue
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox
from archive_import import scan_inputs,materialize_ordered
from engine import tc
import link_engine as net
import ui,storage
from preferences import tr

def size_label(n):
    if n>=1024**3:return f'{n/1024**3:.2f} GB'
    return f'{n/1024**2:.1f} MB' if n else '—'

def inspect_record(d):
    files={}
    packed=d['target']=='zip'
    archive=Path(d['archive']) if d.get('archive') else None
    if packed and archive and archive.is_file():
        items,_=scan_inputs([archive])
        mapping={i.name:i for i in items}
        for key,path in d['results'].items():
            item=mapping.get(Path(path).name)
            if item:files[int(key)]=(item,item.size)
    elif not packed:
        for key,value in d['results'].items():
            try:
                path=Path(value)
                if path.is_file():files[int(key)]=(path,path.stat().st_size)
            except OSError:continue
    ready=len(files)
    if ready==len(d['tracks']):state=1
    elif d.get('errors'):state=3
    elif len(d['results'])>ready and (not packed or archive):state=4
    else:state=2
    return state,files

class History(tk.Toplevel):
    def __init__(self,parent):
        super().__init__(parent)
        self.owner=parent;self.direct=False
        self.withdraw();self.transient(parent);self.configure(bg=ui.SURFACE)
        self.title(tr('Download history','Історія завантажень'));ui.dark_title(self)
        w=min(1000,self.winfo_screenwidth()-54);h=min(720,self.winfo_screenheight()-90)
        x=max(0,min(self.winfo_screenwidth()-w-15,parent.winfo_rootx()+(parent.winfo_width()-w)//2))
        y=max(0,min(self.winfo_screenheight()-h-55,parent.winfo_rooty()))
        self.geometry(f'{w}x{h}+{x}+{y}');self.minsize(850,550)
        self.states=[tr('All','Усі'),tr('Completed','Завершено'),tr('Unfinished','Незавершені'),tr('Errors','Помилки'),tr('Missing','Файл відсутній')]
        self.uid=None;self.copying=False;self.pending=None;self.data=None;self.files={};self.in_editor={}
        root=ttk.Frame(self,padding=(18,14));root.pack(fill='both',expand=True)
        root.columnconfigure(0,weight=1);root.rowconfigure(1,weight=2);root.rowconfigure(4,weight=3)
        def line(i,pad=0):
            f=ttk.Frame(root);f.grid(row=i,column=0,sticky='ew',pady=pad);return f
        def button(f,text,cmd,side='left',primary=False):
            b=ui.button(f,text,cmd,'Primary.TButton' if primary else 'Link.TButton',width=-1)
            b.pack(side=side,padx=3);return b
        header=line(0,(0,10))
        ttk.Label(header,text=self.title(),style='Brand.TLabel').pack(side='left')
        self.filter=ttk.Combobox(header,values=self.states,state='readonly',width=16,style='Link.TCombobox')
        self.filter.current(0);self.filter.pack(side='right')
        self.query=tk.StringVar(self)
        self.search=ttk.Entry(header,textvariable=self.query,width=24)
        self.search.pack(side='right',padx=8)
        ttk.Label(header,text=tr('Search','Пошук'),style='Meta.TLabel').pack(side='right')
        self.filter.bind('<<ComboboxSelected>>',self.render)
        self.query.trace_add('write',lambda *a:self.render())
        def table(index,cols,mode):
            f=ttk.Frame(root);f.grid(row=index,column=0,sticky='nsew')
            tree=ttk.Treeview(f,columns=[c[0] for c in cols],show='headings',selectmode=mode,height=2)
            for key,caption,width in cols:
                tree.heading(key,text=caption,anchor='w')
                tree.column(key,width=width,minwidth=42,stretch=key in ('title','artist'))
            sb=ttk.Scrollbar(f,command=tree.yview);sb.pack(side='right',fill='y')
            tree.configure(yscrollcommand=sb.set);tree.pack(fill='both',expand=True)
            return tree
        self.tree=table(1,[('title',tr('Album / track','Альбом / трек'),190),('date',tr('Updated','Оновлено'),140),('format',tr('Format','Формат'),122),('count',tr('Ready','Готово'),94),('state',tr('Status','Стан'),137),('size',tr('Size','Розмір'),94)],'browse')
        self.tree.bind('<<TreeviewSelect>>',self.changed)
        self.tree.bind('<Control-KeyPress>',lambda e:self.clip(original=True) if ui.copy_key(e) else None)
        self.tree.bind('<<Copy>>',lambda e:self.clip(original=True))
        info=line(2,(9,3))
        self.head=ttk.Label(info,style='Section.TLabel')
        self.import_btn=button(info,tr('Add to timeline','Додати на доріжку'),self.add,'right',True)
        self.open_btn=button(info,tr('Folder','До папки'),self.open_folder,'right')
        self.head.pack(side='left',fill='x',expand=True)
        source=line(3,(0,7))
        self.detail=ttk.Label(source,style='Meta.TLabel',anchor='w',width=1)
        self.detail.pack(fill='x',pady=(0,6))
        self.copy_link=button(source,tr('Copy link','Копіювати посилання'),self.clip,'right')
        self.url=tk.StringVar(self)
        self.url_field=tk.Entry(source,textvariable=self.url,state='readonly',readonlybackground=ui.BG,
                                fg=ui.INK,selectforeground=ui.INK,selectbackground=ui.SELECTED,relief='flat',
                                highlightthickness=1,highlightcolor=ui.ACCENT,highlightbackground=ui.LINE,
                                font=(ui.FONT,10),width=16)
        self.url_field.pack(side='left',fill='both',expand=True,padx=(0,6),ipadx=6)
        self.url_field.bind('<Button-1>',self.highlight_url)
        self.url_field.bind('<Button-3>',lambda e:self.clip())
        self.url_field.bind('<Control-KeyPress>',lambda e:self.clip() if ui.copy_key(e) and
                            (len(self.links())>1 or not self.url_field.selection_present()) else None)
        self.tracks=table(4,[('n','#',49),('title',tr('Track','Композиція'),220),('artist',tr('Artist','Виконавець'),148),('length',tr('Duration','Тривалість'),103),('size',tr('Size','Розмір'),95),('state',tr('Status','Стан'),139)],'extended')
        self.tracks.bind('<<TreeviewSelect>>',self.selected)
        self.tracks.bind('<Control-a>',self.select_all)
        self.tracks.bind('<Double-1>',self.show_details)
        ui.bind_title_copy(self.tracks,lambda key:self.data['tracks'][int(key)-1]['title'],
                           lambda text:self.note.configure(text=text),self.row_url,self.to_player)
        self.note=ttk.Label(root,style='Meta.TLabel',anchor='w')
        self.note.grid(row=5,column=0,sticky='ew',pady=8)
        foot=line(6)
        self.remove=button(foot,tr('Forget','Прибрати'),self.forget)
        self.copy_btn=button(foot,tr('Copy to library','Копіювати в бібліотеку'),self.copy_files)
        self.player_btn=button(foot,tr('Add to player','Додати до плеєра'),self.to_player)
        self.resume_btn=button(foot,tr('Resume','Продовжити'),self.resume,'right',True)
        button(foot,tr('Back','Назад'),self.close,'right')
        self.bind('<Escape>',self.close);self.protocol('WM_DELETE_WINDOW',self.close)
        self.reload();self.deiconify();self.grab_set();self.tree.focus_set()

    def reload(self):
        self.rows=dict(sorted(net.read_history(),key=lambda row:row[1]['updated'],reverse=True))
        self.by_path={Path(c.path):i for i,c in enumerate(self.owner.app.clips)}
        self.by_key={c.history_key:i for i,c in enumerate(self.owner.app.clips) if c.history_key}
        self.index={}
        for uid,d in self.rows.items():
            text=' '.join(str(t.get(k,'') or '') for t in d['tracks'] for k in ('artist','title','collection','album'))
            provider=net.service(d.get('url'),d['tracks'][0].get('spotify'))
            links=' '.join(t.get('link') or '' for t in d['tracks'])
            self.index[uid]=' '.join((text,d.get('url',''),links,provider,d['fmt'])).casefold(),*inspect_record(d)
        self.render()
    def render(self,event=None):
        last=self.uid;self.uid=None
        self.tree.delete(*self.tree.get_children())
        words=self.query.get().casefold().split()
        for uid,d in self.rows.items():
            text,state,files=self.index[uid]
            if self.filter.current() not in (0,state) or not all(w in text for w in words):continue
            t=d['tracks'][0];title=t.get('collection') or t.get('album') or t['title']
            if len(d['tracks'])==1 and t['title']!=title:title=t['title']+'  ·  '+title
            when=time.strftime('%d.%m.%y  %H:%M',time.localtime(d['updated']))
            count=len(d['results']) if d['target']=='zip' and not d.get('archive') else len(files)
            self.tree.insert('','end',iid=uid,values=(title,when,d['fmt'],f"{count} / {len(d['tracks'])}",self.states[state],size_label(sum(v[1] for v in files.values()))))
        ids=self.tree.get_children()
        if ids:self.tree.selection_set(last if last in ids else ids[0])
        self.changed()
    def changed(self,event=None):
        uid=next(iter(self.tree.selection()),None)
        if uid==self.uid and event is not None:return
        self.uid=uid;self.data=d=self.rows.get(uid)
        self.tracks.delete(*self.tracks.get_children());self.files={};self.in_editor={}
        self.folder=None;self.head.configure(text='');self.detail.configure(text='')
        state=0
        if d:
            _,state,self.files=self.index[uid]
            path=Path(d.get('archive') or d['dest'])
            self.folder=path.parent if d['target']=='zip' else path
            src=net.service(d.get('url') or d['tracks'][0].get('link'),d['tracks'][0].get('spotify'))
            duration=sum(t.get('duration',0) for t in d['tracks'])
            for n,(item,_) in self.files.items():
                pos=self.by_key.get(f'{uid}:{n}')
                if pos is None and isinstance(item,Path):pos=self.by_path.get(item)
                if pos is not None:self.in_editor[n]=pos
            present=tr('On timeline','На доріжці')+f" {len(self.in_editor)} / {len(d['tracks'])}"
            self.head.configure(text='   ·   '.join(x for x in (src,tc(duration),present) if x))
            self.detail.configure(text=str(path))
            for n,t in enumerate(d['tracks'],1):
                size=self.files.get(n,(None,0))[1]
                status=tr('Ready','Готово') if n in self.files else tr('Error','Помилка') if str(n) in d.get('errors',{}) else tr('Cached','У кеші') if str(n) in d['results'] and d['target']=='zip' and not d.get('archive') else self.states[4] if str(n) in d['results'] else tr('Waiting','Очікує')
                if n in self.in_editor:status=tr('On timeline','На доріжці')
                self.tracks.insert('','end',iid=str(n),values=(f'{n:02}',t['title'],t.get('artist') or '—',tc(t['duration']) if t.get('duration') else '—',size_label(size),status))
        self.resume_btn.configure(text=tr('Restore','Відновити') if state==4 else tr('Retry','Повторити') if state==3 else tr('Resume','Продовжити'))
        for b,enabled in [(self.remove,d),(self.open_btn,self.folder and self.folder.is_dir()),(self.resume_btn,d and state!=1)]:
            b.configure(state='normal' if enabled and not self.copying else 'disabled')
        self.selected()
    def pick(self):
        selected=self.tracks.selection()
        return [i for i in sorted(map(int,selected)) if i in self.files] if selected else sorted(self.files)
    def selected(self,event=None):
        ids=self.pick()
        missing=[i for i in ids if i not in self.in_editor]
        caption=tr('Add to timeline','Додати на доріжку')
        if ids and not missing:caption=tr('Show on timeline','Показати на доріжці')
        elif len(missing)<len(ids):caption=tr('Add missing','Додати відсутні')+f' ({len(missing)})'
        self.import_btn.configure(text=caption)
        urls=self.links()
        self.url.set(urls[0] if len(urls)==1 else tr('Selected links','Вибрано посилань')+f' · {len(urls)}' if urls else '')
        self.url_field.xview_moveto(0)
        self.copy_link.configure(state='normal' if urls else 'disabled',
                                 text=tr('Copy links','Копіювати посилання')+f' ({len(urls)})' if len(urls)>1 else tr('Copy link','Копіювати посилання'))
        for btn in (self.import_btn,self.copy_btn,self.player_btn):btn.configure(state='normal' if ids and not self.copying else 'disabled')
        if ids:self.player_btn.configure(text=tr('Add to player','Додати до плеєра')+f' ({len(ids)})')
        else:self.player_btn.configure(text=tr('Add to player','Додати до плеєра'))
        if self.copying:return
        if not self.data:msg=tr('No results','Нічого не знайдено') if self.rows else tr('No downloads yet','Завантажень ще немає')
        else:
            msg=tr('Selected','Вибрано')+f' {len(ids)}   ·   '+size_label(sum(self.files[i][1] for i in ids))+'   ·   '+tr('Ctrl+C for titles · Ctrl+Shift+C for links · Double-click for details','Ctrl+C — назви · Ctrl+Shift+C — посилання · Подвійний клік — деталі')
            if len(self.tracks.selection())==1:
                error=self.data.get('errors',{}).get(self.tracks.selection()[0])
                if error:msg=' '.join(error.split())[:115]
        self.note.configure(text=msg)
    def select_all(self,e):
        self.tracks.selection_set(self.tracks.get_children());return 'break'
    def show_details(self,e):
        key=self.tracks.identify_row(e.y)
        if not key:return
        t=self.data['tracks'][int(key)-1]
        info=[t.get(k) for k in ('title','artist','album','year','link')]
        info.extend([self.data.get('archive') or self.data['results'].get(key),self.data.get('errors',{}).get(key)])
        messagebox.showinfo(self.title(),'\n'.join(str(v) for v in info if v),parent=self)
    def row_url(self,key):
        return net.track_url(self.data['tracks'][int(key)-1],self.data.get('url'))
    def links(self,original=False):
        if not self.data:return []
        selected=self.tracks.selection()
        if original or not selected:
            url=net.share_url(self.data.get('url')) or self.row_url('1')
            return [url] if url else []
        return list(dict.fromkeys(url for k in sorted(selected,key=int) if (url:=self.row_url(k))))
    def highlight_url(self,event):
        self.url_field.focus_set()
        self.url_field.selection_range(0,'end')
        return 'break'
    def clip(self,original=False):
        return ui.copy_links(self,self.links(original),lambda msg:self.note.configure(text=msg))
    def close(self,event=None):
        if self.copying:return 'break'
        self.grab_release();self.destroy()
        if self.direct:self.owner.close()
        else:self.owner.grab_set()
        return 'break'
    def open_folder(self):
        try:os.startfile(str(self.folder.resolve()),'explore')
        except OSError as e:messagebox.showerror(self.title(),str(e),parent=self)
    def to_player(self):
        ids=self.pick()
        if not ids or self.copying:return
        files=[self.files[i][0] for i in ids]
        meta=[dict(self.data['tracks'][i-1],url=self.row_url(str(i))) for i in ids]
        owner=self.owner
        app=owner.app
        self.direct=False
        self.close()
        owner.dispose()
        app.open_player().add_files(files,meta)
    def add(self):
        selected=self.pick()
        if not selected or self.copying:return
        ids=[i for i in selected if i not in self.in_editor]
        items=[self.files[i][0] for i in ids]
        origins=[(self.row_url(str(i)),f'{self.uid}:{i}') for i in ids]
        app=self.owner.app
        d=self.owner;self.direct=False;self.close();d.dispose()
        if not items:
            index=self.in_editor[selected[0]]
            app.select(index);app.set_cursor(app.clips[index],0);app.fit();app.tree.focus_set()
        elif isinstance(items[0],Path):app.import_selected(items,origins=origins)
        else:app.import_paths([],archive_tracks=items,origins=origins)
    def copy_files(self):
        items=[self.files[i][0] for i in self.pick()]
        if not items:return
        dest=net.default_dest([net.Track(**t) for t in self.data['tracks']],'folder')
        self.copying=True;self.changed()
        self.note.configure(text=tr('Copying…','Копіювання…'))
        result=queue.Queue()
        def work():
            try:
                if not isinstance(items[0],Path):
                    paths,errors=materialize_ordered(items)
                    if errors:raise OSError(errors[0])
                    sources=list(map(Path,paths))
                else:sources=items
                for src in sources:
                    if src.resolve().parent!=dest.resolve():net.publish(src,dest/src.name,net.Control())
                result.put(None)
            except Exception as e:result.put(str(e))
        def poll():
            if result.empty():self.after(100,poll);return
            error=result.get();self.copying=False;self.changed()
            if error:messagebox.showerror(self.title(),error,parent=self)
            else:
                self.folder=dest
                self.open_btn.configure(state='normal')
                self.detail.configure(text=tr('Saved in ','Збережено в ')+str(dest))
        threading.Thread(target=work,daemon=False).start()
        self.after(100,poll)


    def resume(self):
        try:b=net.Batch.resume(self.uid,self.data,self.owner.app.bin)
        except Exception as e:messagebox.showerror(self.title(),str(e),parent=self);return
        d=self.owner;self.direct=False;self.close()
        d.entry.delete(0,'end');d.entry.insert(0,b.url);d.scanned=b.url
        d.show_saved_name(b.template,b.tracks)
        d.target.current(d.destinations.index(b.target));d.parallel.set(str(b.parallel));d.fmt.set(b.fmt);d.help()
        d.tracks=b.tracks;d.previous=d.tracks;d.batch=b
        d.stats={i:(tr('Done','Готово'),1,0,0) for i in b.results}
        d.cv.yview_moveto(0);d.count();d.run_batch()
    def forget(self):
        if not messagebox.askyesno(self.title(),tr('Remove this entry and unfinished cache? Saved files and archives will remain.','Прибрати запис і незавершені дані? Збережені файли й архіви залишаться.'),parent=self):return
        folder=net.history_dir()/self.uid
        try:
            with net.lock_queue(folder):
                if (folder/'parts').exists():shutil.rmtree(folder/'parts')
                (folder/'queue.json').unlink()
            (folder/'lock').unlink(missing_ok=True)
            (folder/'queue.tmp').unlink(missing_ok=True)
            folder.rmdir()
        except Exception as e:messagebox.showerror(self.title(),str(e),parent=self)
        self.reload()
