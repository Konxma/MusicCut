"""MusicCut desktop presentation. Design: dark audio editor."""
import preferences as prefs
from preferences import tr
import tkinter as tk
from tkinter import ttk
import tkinter.font as tkfont
from pathlib import Path
import math
from engine import tc

# Shared roles. Only the selected audio and primary commands carry the accent.
def palette():
    global BG,SURFACE,RAISED,LINE,INK,SECONDARY,MUTED,ACCENT,ACCENT_HOVER,SELECTED,FOCUS,TIMELINE,RULER,GRID,CLIP,CLIP_EDGE,WAVE,ACTIVE_CLIP,ACTIVE_WAVE,HANDLE
    if prefs.theme=="dark":
        BG='#090A0C'; SURFACE='#131518'; RAISED='#21252A'; LINE='#30363C'
        INK='#F3F5F7'; SECONDARY='#B2BDC6'; MUTED='#96A2AF'
        ACCENT='#65E4C5'; ACCENT_HOVER='#86F3D7'; SELECTED='#184D44'; FOCUS='#54D6BB'
        TIMELINE='#0D1014'; RULER='#181D22'; GRID='#262F37'; CLIP='#293640'
        CLIP_EDGE='#52666D'; WAVE='#9DB3B8'; ACTIVE_CLIP='#22564F'; ACTIVE_WAVE='#A5E4D8'; HANDLE='#63D3BE'
    else:
        BG='#F5F6F6'; SURFACE='#FFFFFF'; RAISED='#EDF0F0'; LINE='#D9DEDF'
        INK='#202B2D'; SECONDARY='#506265'; MUTED='#647477'
        ACCENT='#16756C'; ACCENT_HOVER='#105D56'; SELECTED='#D7EEEA'; FOCUS='#218C80'
        TIMELINE='#F9FBFC'; RULER='#EAF0F2'; GRID='#DFE7E9'; CLIP='#E4EDF2'
        CLIP_EDGE='#A7BEC8'; WAVE='#496D80'; ACTIVE_CLIP='#D4F1EA'; ACTIVE_WAVE='#14695F'; HANDLE='#107568'
palette()
FONT='Segoe UI'; MONO='Consolas'

def copy_titles(widget,titles,feedback,links=False):
    if not titles:return 'break'
    try:
        widget.clipboard_clear()
        widget.clipboard_append('\n'.join(titles))
    except tk.TclError:
        feedback(tr('Clipboard busy. Try again.','Буфер обміну зайнятий. Спробуй ще раз.'))
    else:
        if links:feedback(tr('Link copied','Посилання скопійовано') if len(titles)==1 else
                          tr('Links copied','Посилання скопійовано')+f' · {len(titles)}')
        else:feedback(tr('Copied','Скопійовано') if len(titles)==1 else
                      tr('Titles copied','Назви скопійовано')+f' · {len(titles)}')
    return 'break'

def copy_links(widget,links,feedback):
    clean=list(dict.fromkeys(url for url in links if url))
    if not clean:
        feedback(tr('No source link for this track','Для цього треку немає посилання'))
        return 'break'
    return copy_titles(widget,clean,feedback,links=True)

def copy_key(e):
    return e.keycode==67 or e.keysym.lower() in ('c','cyrillic_es')

def bind_title_copy(tree,get_title,feedback,get_url=None,add_player=None):
    def copy(link=False):
        if link and get_url:return copy_links(tree,[get_url(key) for key in tree.selection()],feedback)
        return copy_titles(tree,[get_title(key) for key in tree.selection()],feedback)
    menu=tk.Menu(tree,tearoff=False,bg=SURFACE,fg=INK,activebackground=SELECTED,activeforeground=INK)
    menu.add_command(label=tr('Copy title','Копіювати назву'),accelerator='Ctrl+C',command=copy)
    if get_url:menu.add_command(label=tr('Copy link','Копіювати посилання'),accelerator='Ctrl+Shift+C',command=lambda:copy(True))
    if add_player:menu.add_command(label=tr('Add to player','Додати до плеєра'),command=add_player)
    def popup(event):
        row=tree.identify_row(event.y)
        if not row:return
        tree.focus_set()
        if row not in tree.selection():tree.selection_set(row)
        if get_url:menu.entryconfigure(1,state='normal' if any(get_url(k) for k in tree.selection()) else 'disabled')
        menu.tk_popup(event.x_root,event.y_root)
        return 'break'
    tree.bind('<Button-3>',popup)
    tree.bind('<Control-KeyPress>',lambda e:copy(e.state&1) if copy_key(e) else None)
    tree.bind('<<Copy>>',lambda e:copy())
    return menu

def install_space(app):
    """Route plain Space before Tk's focused button can invoke a second command."""
    import time
    tag='MusicCutSpace'
    def mapped(e):
        w=e.widget
        if isinstance(w,tk.Misc) and tag not in w.bindtags():w.bindtags((tag,)+w.bindtags())
    def release(e):
        app.space_down=0
    def press(e):
        if e.state & (1|4|8|0x20000):return
        focus=e.widget
        if isinstance(focus,(ttk.Entry,tk.Entry,tk.Text,tk.Spinbox)) and str(focus.cget('state'))=='normal':
            return
        parent=focus.winfo_toplevel()
        px,py=parent.winfo_pointerxy()
        try:target=parent.winfo_containing(px,py)
        except (KeyError,tk.TclError):return
        now=time.monotonic()
        held=app.space_down and now-app.space_down<1.2
        app.space_down=now
        if held:return 'break'
        if target is not None and target.winfo_toplevel() is parent:
            x,y=px-target.winfo_rootx(),py-target.winfo_rooty()
            if isinstance(target,ttk.Widget) and target.instate(['disabled']):return 'break'
            if hasattr(target,'hover_space'):
                target.hover_space(x,y)
                return 'break'
            if isinstance(target,(ttk.Button,ttk.Checkbutton,ttk.Radiobutton,tk.Button,tk.Checkbutton,tk.Radiobutton)):
                target.invoke()
                return 'break'
            if isinstance(target,ttk.Treeview):
                key=target.identify_row(y)
                if key:
                    target.selection_set(key)
                    target.focus(key)
                    target.focus_set()
                    return 'break'
            if isinstance(target,ttk.Combobox):
                target.focus_set()
                target.event_generate('<Down>')
                return 'break'
            if isinstance(target,ttk.Scale):
                start,end=target.coords(float(target['from']))[0],target.coords(float(target['to']))[0]
                if start!=end:target.set(float(target['from'])+(float(target['to'])-float(target['from']))*max(0,min(1,(x-start)/(end-start))))
                return 'break'
        if parent is app:
            app.space(e)
            return 'break'
        if app.player and parent is app.player.window:
            app.player.toggle()
            return 'break'
        # Preserve native keyboard activation in other dialogs.
    app.space_down=0
    app.bind_all('<Map>',mapped,add='+')
    app.bind_class(tag,'<KeyPress-space>',press)
    app.bind_class(tag,'<KeyRelease-space>',release)

def dark_title(window):
    import ctypes
    def apply():
        try:
            hwnd=ctypes.c_void_p(ctypes.windll.user32.GetParent(ctypes.c_void_p(window.winfo_id())))
            enabled=ctypes.c_int(prefs.theme=='dark')
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(enabled),4)
        except (AttributeError, OSError, ValueError, tk.TclError):
            pass
    if window.winfo_ismapped():apply();return
    window.bind('<Map>',lambda e: apply() if e.widget is window else None,add='+')

def light_theme(app):
    s=ttk.Style(app);s.theme_use('clam')
    s.configure('.',font=(FONT,10),foreground=INK,background=SURFACE)
    s.configure('TFrame',background=SURFACE);s.configure('Page.TFrame',background=BG)
    s.configure('TLabel',foreground=INK,background=SURFACE)
    s.configure('Page.TLabel',foreground=INK,background=BG)
    s.configure('Meta.TLabel',font=(FONT,10),foreground=SECONDARY,background=SURFACE)
    s.configure('Section.TLabel',font=('Segoe UI Semibold',13),foreground=INK,background=SURFACE)
    s.configure('Brand.TLabel',font=('Segoe UI Semibold',17),foreground=INK,background=SURFACE)
    s.configure('Time.TLabel',font=(MONO,16),foreground=INK,background=SURFACE)
    s.configure('SmallTime.TLabel',font=(MONO,11),foreground=SECONDARY,background=SURFACE)
    s.configure('TButton',font=(FONT,10),padding=(12,8),background=RAISED,foreground=INK,relief='flat',borderwidth=1,bordercolor=LINE,lightcolor=RAISED,darkcolor=RAISED,focuscolor=FOCUS)
    s.map('TButton',background=[('disabled',BG),('pressed','#DDE7E5'),('active','#DFE7E6')],foreground=[('disabled','#5D6D71')],bordercolor=[('focus',FOCUS),('active','#A8B9B9')],lightcolor=[('active','#DFE7E6')],darkcolor=[('active','#DFE7E6')],relief=[('pressed','flat')])
    s.configure('Primary.TButton',font=('Segoe UI Semibold',10),padding=(14,8),background=ACCENT,foreground=SURFACE,bordercolor=ACCENT,lightcolor=ACCENT,darkcolor=ACCENT,focuscolor=SURFACE)
    s.map('Primary.TButton',background=[('disabled','#DCE5E3'),('pressed','#0D5049'),('active',ACCENT_HOVER)],foreground=[('disabled','#4C6262')],bordercolor=[('focus','#0D5049'),('active',ACCENT_HOVER)],lightcolor=[('active',ACCENT_HOVER)],darkcolor=[('active',ACCENT_HOVER)])
    s.configure('Quiet.TButton',padding=(10,8),borderwidth=0,bordercolor=SURFACE,background=SURFACE)
    s.configure('Danger.TButton',foreground='#9C4242')
    s.map('Danger.TButton',background=[('disabled',BG),('active','#F5E8E8')],foreground=[('disabled','#5D6D71')],bordercolor=[('focus',FOCUS)])
    s.configure('TEntry',font=(MONO,12),padding=(10,8),fieldbackground=SURFACE,foreground=INK,bordercolor=LINE,lightcolor=SURFACE,darkcolor=SURFACE,insertcolor=ACCENT,selectbackground=SELECTED,selectforeground=INK)
    s.map('TEntry',fieldbackground=[('disabled',BG)],foreground=[('disabled','#5D6D71')],bordercolor=[('focus',FOCUS)])
    s.configure('Treeview',font=(FONT,10),rowheight=36,background=SURFACE,fieldbackground=SURFACE,foreground=INK,borderwidth=0,lightcolor=SURFACE,darkcolor=SURFACE,bordercolor=SURFACE)
    s.configure('Treeview.Heading',font=('Segoe UI Semibold',10),padding=(8,8),relief='flat',background=RAISED,foreground=SECONDARY,borderwidth=0,lightcolor=RAISED,darkcolor=RAISED,bordercolor=RAISED)
    s.map('Treeview',background=[('selected',SELECTED)],foreground=[('selected','#164F48')])
    s.map('Treeview.Heading',background=[('active',RAISED)],relief=[('active','flat')])
    s.configure('Horizontal.TScale',background=SURFACE,troughcolor='#DDE5E4',bordercolor=SURFACE,lightcolor=ACCENT,darkcolor=ACCENT,sliderrelief='flat')
    s.configure('Horizontal.TScrollbar',background='#B8C7C8',troughcolor='#E5EAEA',bordercolor='#E5EAEA',lightcolor='#B8C7C8',darkcolor='#B8C7C8',arrowcolor=SECONDARY,relief='flat',arrowsize=12)
    s.configure('Vertical.TScrollbar',background='#C2CECE',troughcolor=SURFACE,bordercolor=SURFACE,lightcolor='#C2CECE',darkcolor='#C2CECE',arrowcolor=SECONDARY,relief='flat',arrowsize=12)
    for axis in ('Horizontal','Vertical'):
        s.map(axis+'.TScrollbar',background=[('disabled','#D1DCDD'),('active','#8BA5A9'),('!disabled','#AFBFC2')],
              troughcolor=[('!active','#F0F4F4'),('active','#E7EEEE')])
    s.configure('TRadiobutton',indicatorbackground=RAISED,indicatorforeground=ACCENT,background=SURFACE,foreground=INK,padding=5)
    s.map('TRadiobutton',foreground=[('disabled','#5D6D71')],background=[('active',BG)])

def theme(app):
    if prefs.theme=='light':return light_theme(app)
    s=ttk.Style(app);s.theme_use('clam')
    s.configure('.',font=(FONT,10),foreground=INK,background=SURFACE)
    s.configure('TFrame',background=SURFACE);s.configure('Page.TFrame',background=BG)
    s.configure('TLabel',foreground=INK,background=SURFACE)
    s.configure('Page.TLabel',foreground=INK,background=BG)
    s.configure('Meta.TLabel',font=(FONT,10),foreground=SECONDARY,background=SURFACE)
    s.configure('Section.TLabel',font=('Segoe UI Semibold',13),foreground=INK,background=SURFACE)
    s.configure('Brand.TLabel',font=('Segoe UI Semibold',17),foreground=INK,background=SURFACE)
    s.configure('Time.TLabel',font=(MONO,16),foreground=INK,background=SURFACE)
    s.configure('SmallTime.TLabel',font=(MONO,11),foreground=SECONDARY,background=SURFACE)
    s.configure('TButton',font=(FONT,10),padding=(12,8),background=RAISED,foreground=INK,relief='flat',borderwidth=1,bordercolor=LINE,lightcolor=RAISED,darkcolor=RAISED,focuscolor=FOCUS)
    s.map('TButton',background=[('disabled',BG),('pressed','#38444B'),('active','#303A41')],foreground=[('disabled','#829194')],bordercolor=[('focus',FOCUS),('active','#51636A')],lightcolor=[('active','#303A41')],darkcolor=[('active','#303A41')],relief=[('pressed','flat')])
    s.configure('Primary.TButton',font=('Segoe UI Semibold',10),padding=(14,8),background=ACCENT,foreground=SURFACE,bordercolor=ACCENT,lightcolor=ACCENT,darkcolor=ACCENT,focuscolor=SURFACE)
    s.map('Primary.TButton',background=[('disabled','#252D30'),('pressed','#48BFA4'),('active',ACCENT_HOVER)],foreground=[('disabled','#93A1AC')],bordercolor=[('focus','#48BFA4'),('active',ACCENT_HOVER)],lightcolor=[('active',ACCENT_HOVER)],darkcolor=[('active',ACCENT_HOVER)])
    s.configure('Quiet.TButton',padding=(10,8),borderwidth=0,bordercolor=SURFACE,background=SURFACE)
    s.configure('Danger.TButton',foreground='#FF969B')
    s.map('Danger.TButton',background=[('disabled',BG),('active','#50282F')],foreground=[('disabled','#8B9394')],bordercolor=[('focus',FOCUS)])
    s.configure('TEntry',font=(MONO,12),padding=(10,8),fieldbackground=SURFACE,foreground=INK,bordercolor=LINE,lightcolor=SURFACE,darkcolor=SURFACE,insertcolor=ACCENT,selectbackground=SELECTED,selectforeground=INK)
    s.map('TEntry',fieldbackground=[('disabled',BG)],foreground=[('disabled','#778587')],bordercolor=[('focus',FOCUS)])
    s.configure('Treeview',font=(FONT,10),rowheight=36,background=SURFACE,fieldbackground=SURFACE,foreground=INK,borderwidth=0,lightcolor=SURFACE,darkcolor=SURFACE,bordercolor=SURFACE)
    s.configure('Treeview.Heading',font=('Segoe UI Semibold',10),padding=(8,8),relief='flat',background=RAISED,foreground=SECONDARY,borderwidth=0,lightcolor=RAISED,darkcolor=RAISED,bordercolor=RAISED)
    s.map('Treeview',background=[('selected',SELECTED)],foreground=[('selected','#D0FFF5')])
    s.map('Treeview.Heading',background=[('active',RAISED)],relief=[('active','flat')])
    s.configure('Horizontal.TScale',background=SURFACE,troughcolor='#35454A',bordercolor=SURFACE,lightcolor=ACCENT,darkcolor=ACCENT,sliderrelief='flat')
    s.configure('Horizontal.TScrollbar',background='#43535F',troughcolor='#171C21',bordercolor='#171C21',lightcolor='#43535F',darkcolor='#43535F',arrowcolor=SECONDARY,relief='flat',arrowsize=12)
    s.configure('Vertical.TScrollbar',background='#43535F',troughcolor=SURFACE,bordercolor=SURFACE,lightcolor='#43535F',darkcolor='#43535F',arrowcolor=SECONDARY,relief='flat',arrowsize=12)
    for axis in ('Horizontal','Vertical'):
        s.map(axis+'.TScrollbar',background=[('disabled','#273036'),('active','#637780'),('!disabled','#43535F')],troughcolor=[('!active',BG),('active',BG)])
    s.configure('TRadiobutton',indicatorbackground=RAISED,indicatorforeground=ACCENT,background=SURFACE,foreground=INK,padding=5)
    s.map('TRadiobutton',foreground=[('disabled','#7A8A8B')],background=[('active',BG)])

def line(parent,side='top'):
    tk.Frame(parent,bg=LINE,height=1 if side in ('top','bottom') else 0,width=1 if side in ('left','right') else 0).pack(side=side,fill='x' if side in ('top','bottom') else 'y')

def button(parent,text,command,style='TButton',**kw):
    return ttk.Button(parent,text=text,command=command,style=style,**kw)

def transition_text():
    return tr('Transition','Перехід')+' · '+(tr(f'{prefs.fade_ms} ms',f'{prefs.fade_ms} мс') if prefs.fade_ms else tr('Off','Вимкнено'))

def transitions(app):
    win=tk.Toplevel(app)
    win.title(tr('Track transitions','Переходи між треками'))
    win.transient(app)
    win.resizable(False,False)
    dark_title(win)
    body=ttk.Frame(win,padding=20)
    body.pack(fill='both',expand=True)
    ttk.Label(body,text=tr('Crossfade duration','Тривалість плавного переходу'),font=('Segoe UI Semibold',14)).pack(anchor='w')
    ttk.Label(body,text=tr('Playback only. Export and original files stay unchanged.',
        'Лише для прослуховування. Експорт і оригінали без змін.'),style='Meta.TLabel').pack(anchor='w',pady=(4,16))
    value=tk.StringVar(win,str(prefs.fade_ms))
    row=ttk.Frame(body)
    row.pack(fill='x')
    slider=ttk.Scale(row,from_=0,to=prefs.MAX_FADE,length=275)
    slider.pack(side='left',fill='x',expand=True,padx=(0,14))
    field=ttk.Entry(row,width=6,textvariable=value,justify='center')
    field.pack(side='left')
    ttk.Label(row,text=tr(' ms',' мс')).pack(side='left')
    def choose(ms):
        value.set(str(ms))
    def changed(*_):
        n=value.get().strip()
        valid=n.isdecimal() and len(n)<=3 and int(n)<=prefs.MAX_FADE
        if valid:slider.set(int(n))
        apply.configure(state='normal' if valid else 'disabled')
        note.configure(text=tr('Applies next time you start playback.','Зміни діятимуть із наступного запуску відтворення.') if valid else tr('Enter 0–500 ms.','Введи від 0 до 500 мс.'))
    presets=ttk.Frame(body)
    presets.pack(fill='x',pady=(14,8))
    for n,label in [(0,tr('Off','Вимкнути')),(8,tr('Default · 8 ms','Базові · 8 мс')),(50,'50'),(150,'150'),(500,'500')]:
        button(presets,label,lambda n=n:choose(n),'Quiet.TButton',width=-1).pack(side='left',padx=(0,4))
    note=ttk.Label(body,style='Meta.TLabel')
    note.pack(anchor='w')
    actions=ttk.Frame(body)
    actions.pack(fill='x',pady=(18,0))
    def commit():
        old=prefs.fade_ms
        prefs.fade_ms=int(value.get())
        try:prefs.save()
        except OSError as exc:
            from tkinter import messagebox
            prefs.fade_ms=old
            messagebox.showerror(win.title(),str(exc),parent=win)
            return
        app.transition_btn.configure(text=transition_text())
        win.destroy()
    apply=button(actions,tr('Save','Зберегти'),commit,'Primary.TButton')
    apply.pack(side='right')
    button(actions,tr('Cancel','Скасувати'),win.destroy,'Quiet.TButton').pack(side='right',padx=8)
    value.trace_add('write',changed)
    changed()
    slider.configure(command=lambda v:choose(round(float(v))) if value.get()!=str(round(float(v))) else None)
    win.bind('<Escape>',lambda e:win.destroy())
    win.bind('<Return>',lambda e:apply.invoke())
    win.update_idletasks()
    win.geometry(f'+{max(0,app.winfo_rootx()+(app.winfo_width()-win.winfo_width())//2)}+{max(0,app.winfo_rooty()+(app.winfo_height()-win.winfo_height())//2)}')
    win.grab_set()
    field.focus_set()
    field.selection_range(0,'end')
    return win

def build(app):
    theme(app)
    dark_title(app)
    app.window_icon=tk.PhotoImage(width=32,height=32)
    for x,hh in ((5,9),(10,20),(16,28),(22,16),(27,10)):
        y=(32-hh)//2;app.window_icon.put(ACCENT,to=(x-1,y+1,x+2,y+hh-1));app.window_icon.put(ACCENT,to=(x,y,x+1,y+hh))
    app.iconphoto(True,app.window_icon)
    top=ttk.Frame(app,padding=(24,12));top.pack(fill='x')
    brand=ttk.Frame(top);brand.pack(side='left')
    # An authored waveform mark, not an emoji or an unrelated illustration.
    mark=tk.Canvas(brand,width=34,height=34,bg=SURFACE,highlightthickness=0,takefocus=0);mark.pack(side='left',padx=(0,10))
    for x,h in ((5,9),(11,20),(17,28),(23,16),(29,10)):
        mark.create_line(x,17-h/2,x,17+h/2,width=3,fill=ACCENT,capstyle='round')
    stack=ttk.Frame(brand);stack.pack(side='left')
    ttk.Label(stack,text='MusicCut',style='Brand.TLabel').pack(anchor='w')
    ttk.Label(stack,text=tr('Audio editor','Редактор аудіо'),style='Meta.TLabel').pack(anchor='w')
    edits=ttk.Frame(top);edits.pack(side='left',padx=(16,0));app.undo_btn=button(edits,tr('Undo · Ctrl+Z','Назад · Ctrl+Z'),app.undo,'Quiet.TButton');app.undo_btn.pack(side='left');app.redo_btn=button(edits,tr('Redo · Ctrl+Y','Вперед · Ctrl+Y'),app.redo,'Quiet.TButton');app.redo_btn.pack(side='left',padx=(4,0))
    app.settings_btn=button(top,tr('FFmpeg settings','FFmpeg'),app.configure_ffmpeg,'Quiet.TButton');app.settings_btn.pack(side='right')
    app.save_btn=button(top,tr('Save project','Зберегти проєкт'),app.save_project,'Quiet.TButton');app.save_btn.pack(side='right',padx=(0,8))
    app.open_btn=button(top,tr('Open project','Відкрити проєкт'),app.open_project,'Quiet.TButton');app.open_btn.pack(side='right')
    from player_view import icons
    app.transport_icons=icons(app)
    app.player_btn=button(top,tr('Player','Плеєр'),app.open_player,'Choice.TButton',width=-1,
                          image=app.transport_icons['player'],compound='left')
    app.player_btn.pack(side='left',padx=(12,0))
    line(app)

    # Compact tool row: import, transport and export are in one reading order.
    controls=ttk.Frame(app,padding=(24,12));controls.pack(fill='x')
    app.add=button(controls,tr('Add tracks / ZIP','Додати треки / ZIP'),app.import_files,'Primary.TButton');app.add.pack(side='left')
    from link_dialog import link_icon
    app.link_icon=link_icon(app)
    app.link_btn=button(controls,tr('Import from link','Імпорт за посиланням'),app.import_link,image=app.link_icon,compound='left')
    app.link_btn.pack(side='left',padx=(7,0))
    tk.Frame(controls,bg=LINE,width=1,height=28).pack(side='left',padx=12)
    app.play_btn=button(controls,tr('Play timeline','Слухати доріжку'),app.play_timeline);app.play_btn.pack(side='left')
    app.stop_btn=button(controls,tr('Stop','Стоп'),app.stop_audio,width=5);app.stop_btn.pack(side='left',padx=(8,0))
    app.export_all_btn=button(controls,tr('Export mix','Експорт доріжки'),lambda:app.export_dialog(False),'Primary.TButton');app.export_all_btn.pack(side='right')
    app.total=ttk.Label(controls,text='00:00.000',style='Time.TLabel');app.total.pack(side='right',padx=(8,16))
    app.count=ttk.Label(controls,text=tr('Tracks: 0','Треків: 0'),style='Meta.TLabel');app.count.pack(side='right')
    def compact(e):
        small=e.width<1100
        if getattr(controls,'compact',None)==small:return
        controls.compact=small
        app.play_btn.configure(text=tr('Play','Слухати') if small else tr('Play timeline','Слухати доріжку'),width=8 if small else -1)
        app.export_all_btn.configure(text=tr('Export','Експорт') if small else tr('Export mix','Експорт доріжки'))
    controls.bind('<Configure>',compact)

    # Reserve the footer before the resizable content so it never clips at the minimum size.
    footer=ttk.Frame(app,padding=(20,5));footer.pack(side='bottom',fill='x')
    style=ttk.Style(app)
    style.configure('Choice.TButton',padding=(9,4),font=(FONT,10))
    style.configure('Current.TButton',padding=(9,4),font=('Segoe UI Semibold',10),background=SELECTED,foreground=INK,lightcolor=SELECTED,darkcolor=SELECTED,bordercolor=FOCUS)
    app.options={}
    for key,choices in [('theme',[('light',tr('Light','Світла')),('dark',tr('Dark','Темна'))]),('language',[('uk','Українська'),('en','English')])]:
        group=ttk.Frame(footer);group.pack(side='right',padx=(14,0))
        for value,label in choices:
            current=getattr(prefs,key)==value
            opt=button(group,label,lambda k=key,v=value:app.appearance(k,v),'Current.TButton' if current else 'Choice.TButton')
            opt.pack(side='left',padx=1)
            app.options[value]=opt
    import storage
    app.folder_btn=button(footer,tr('Save location','Папка збереження'),lambda:storage.settings(app),'Choice.TButton')
    app.folder_btn.pack(side='right')
    app.history_btn=button(footer,tr('History','Історія'),app.download_history,'Choice.TButton')
    app.history_btn.pack(side='right',padx=(0,6))
    ttk.Label(footer,textvariable=app.status,style='Meta.TLabel').pack(side='left',fill='x',expand=True)
    line(app,side='bottom')

    # The waveform is the signature content. All surrounding chrome stays quiet.
    main=ttk.Frame(app,style='Page.TFrame',padding=(24,12,24,12));main.pack(fill='both',expand=True);main.columnconfigure(0,weight=1);main.rowconfigure(0,weight=1)
    tl=tk.Frame(main,bg=SURFACE,highlightbackground=LINE,highlightthickness=1);tl.grid(row=0,column=0,sticky='nsew');tl.columnconfigure(0,weight=1);tl.rowconfigure(1,weight=1)
    heading=ttk.Frame(tl,padding=(16,8));heading.grid(row=0,column=0,sticky='ew')
    ttk.Label(heading,text=tr('Timeline','Часова доріжка'),style='Section.TLabel').pack(side='left')
    app.position_label=ttk.Label(heading,text=tr('Position 00:00.000','Позиція 00:00.000'),style='SmallTime.TLabel');app.position_label.pack(side='right')
    app.cv=tk.Canvas(tl,bg=TIMELINE,height=110,highlightthickness=0,cursor='arrow');app.cv.grid(row=1,column=0,sticky='nsew',padx=12)
    app.cv.hover_space=app.space_wave
    scroll=ttk.Scrollbar(tl,orient='horizontal',command=app.cv.xview);scroll.grid(row=2,column=0,sticky='ew',padx=12)
    app.cv.configure(xscrollcommand=scroll.set)
    app.cv.bind('<Configure>',lambda e:app.draw());app.cv.bind('<Button-1>',app.press);app.cv.bind('<B1-Motion>',app.move);app.cv.bind('<ButtonRelease-1>',app.release);app.cv.bind('<Motion>',app.hover);app.cv.bind('<MouseWheel>',lambda e:app.cv.xview_scroll(-int(e.delta/120)*3,'units'))
    zoom=ttk.Frame(tl,padding=(16,4));zoom.grid(row=3,column=0,sticky='ew')
    ttk.Label(zoom,text=tr('Zoom','Масштаб'),style='Meta.TLabel').pack(side='left');app.z=tk.DoubleVar(value=app.scale)
    ttk.Scale(zoom,from_=0.03,to=50,variable=app.z,command=app.zoom,length=132).pack(side='left',padx=8)
    button(zoom,tr('Fit','Вмістити'),app.fit,'Quiet.TButton').pack(side='left')
    app.zoom_bar=zoom
    for widget in (zoom,*zoom.winfo_children()):
        widget.bind('<MouseWheel>',app.wheel_zoom)
    app.transition_btn=button(zoom,transition_text(),lambda:transitions(app),'Quiet.TButton',width=-1)
    app.transition_btn.pack(side='left',padx=6)
    ttk.Label(zoom,text=tr('Scroll over Zoom · Drag to seek · Drag edges to trim','Колесо над масштабом · Краї — обрізання'),style='Meta.TLabel').pack(side='right')

    # One integrated lower work area, not a collection of unrelated cards.
    lower=tk.Frame(main,bg=SURFACE,highlightbackground=LINE,highlightthickness=1);lower.grid(row=1,column=0,sticky='ew',pady=(12,0))
    lower.columnconfigure(0,weight=5,uniform='panes');lower.columnconfigure(2,weight=4,uniform='panes')
    ls=ttk.Frame(lower,padding=(16,12));ls.grid(row=0,column=0,sticky='nsew')
    tk.Frame(lower,bg=LINE,width=1).grid(row=0,column=1,sticky='ns')
    ed=ttk.Frame(lower,padding=(16,12));ed.grid(row=0,column=2,sticky='nsew')
    h=ttk.Frame(ls);h.pack(fill='x',pady=(0,8));ttk.Label(h,text=tr('Tracks','Треки'),style='Section.TLabel').pack(side='left')
    app.clear_btn=button(h,tr('Clear timeline','Очистити доріжку'),app.clear_timeline,'Choice.TButton',width=-1)
    app.clear_btn.pack(side='right',padx=(12,0))
    ttk.Label(h,text=tr('Drag to reorder','Перетягніть для зміни порядку'),style='Meta.TLabel').pack(side='right')
    table=ttk.Frame(ls);table.pack(fill='both',expand=True)
    app.tree=ttk.Treeview(table,columns=('name','time','format'),show='headings',height=3,selectmode='browse')
    app.tree.heading('name',text=tr('Title','Назва'),anchor='w');app.tree.heading('time',text=tr('Duration','Тривалість'),anchor='e');app.tree.heading('format',text=tr('Format','Формат'),anchor='w')
    app.tree.column('name',width=192,minwidth=105,stretch=True);app.tree.column('time',width=98,minwidth=90,stretch=False,anchor='e');app.tree.column('format',width=140,minwidth=100,stretch=False,anchor='w')
    vs=ttk.Scrollbar(table,orient='vertical',command=app.tree.yview);vs.pack(side='right',fill='y');app.tree.configure(yscrollcommand=vs.set);app.tree.pack(side='left',fill='both',expand=True);app.tree.bind('<<TreeviewSelect>>',app.tree_select)
    app.tree.bind('<ButtonPress-1>',app.row_press);app.tree.bind('<B1-Motion>',app.row_motion);app.tree.bind('<ButtonRelease-1>',app.row_release)
    def track_title(key):
        clip=app.clips[int(key)]
        return clip.title or Path(clip.name).stem
    bind_title_copy(app.tree,track_title,app.status.set,lambda key:app.clips[int(key)].source_url,app.to_player)
    def listen_row(x,y):
        key=app.tree.identify_row(y)
        if key and app.shortcut_allowed(True):
            i=int(key)
            if app.proc and app.proc.position[0] is app.clips[i]:app.stop()
            else:app.select(i);app.play_selected()
        elif not key:app.space(None)
    app.tree.hover_space=listen_row
    order=ttk.Frame(ls);order.pack(fill='x',pady=(8,0));app.up_btn=button(order,tr('Move up','Раніше'),lambda:app.reorder(-1));app.up_btn.pack(side='left');app.down_btn=button(order,tr('Move down','Пізніше'),lambda:app.reorder(1));app.down_btn.pack(side='left',padx=8);app.remove_btn=button(order,tr('Remove','Видалити'),app.remove,'Danger.TButton');app.remove_btn.pack(side='right')

    app.enqueue_btn=button(order,tr('To player','У плеєр'),app.to_player,width=-1)
    app.enqueue_btn.pack(side='left')
    eh=ttk.Frame(ed);eh.pack(fill='x');ttk.Label(eh,text=tr('Trim track','Обрізання треку'),style='Section.TLabel').pack(side='left');app.clip_length=ttk.Label(eh,text='—',style='SmallTime.TLabel');app.clip_length.pack(side='right')
    app.clip_name=tk.StringVar(value=tr('Select a track','Оберіть трек'));app.info=tk.StringVar(value='');app.name_label=ttk.Label(ed,textvariable=app.clip_name,font=('Segoe UI Semibold',11));app.name_label.pack(anchor='w',pady=(8,2));ttk.Label(ed,textvariable=app.info,style='Meta.TLabel').pack(anchor='w')
    form=ttk.Frame(ed);form.pack(fill='x',pady=(10,0));form.columnconfigure(0,weight=1,uniform='times');form.columnconfigure(1,weight=1,uniform='times')
    app.start=tk.StringVar(value='00:00.000');app.end=tk.StringVar(value='00:00.000')
    ttk.Label(form,text=tr('Start','Початок'),style='Meta.TLabel').grid(row=0,column=0,sticky='w',pady=(0,4));ttk.Label(form,text=tr('End','Кінець'),style='Meta.TLabel').grid(row=0,column=1,sticky='w',padx=(8,0),pady=(0,4))
    app.e1=ttk.Entry(form,textvariable=app.start,width=12);app.e1.grid(row=1,column=0,sticky='ew');app.e2=ttk.Entry(form,textvariable=app.end,width=12);app.e2.grid(row=1,column=1,sticky='ew',padx=(8,0));app.e1.bind('<Return>',lambda e:app.bounds());app.e2.bind('<Return>',lambda e:app.bounds())
    row=ttk.Frame(ed);row.pack(fill='x',pady=(8,0));app.apply_btn=button(row,tr('Apply','Застосувати'),app.bounds,'Primary.TButton');app.apply_btn.pack(side='left');app.reset_btn=button(row,tr('Reset','Скинути'),app.reset);app.reset_btn.pack(side='left',padx=8);app.listen_btn=button(row,tr('Play','Слухати'),app.play_selected);app.listen_btn.pack(side='right')
    app.export_clip_btn=button(ed,tr('Export track','Експорт вибраного треку'),lambda:app.export_dialog(True));app.export_clip_btn.pack(fill='x',pady=(8,0))
    def shortcut(action,exclude_entries=False):
        def invoke(e):
            if app.shortcut_allowed(exclude_entries):action();return 'break'
        return invoke
    app.bind('<Control-o>',shortcut(app.import_files));app.bind('<Control-s>',shortcut(app.save_project));app.bind('<Control-Shift-O>',shortcut(app.open_project));app.bind('<space>',app.space);app.bind('<Shift-space>',app.preview_single);app.bind('<Delete>',shortcut(app.remove,True));app.bind('<Control-z>',app.undo);app.bind('<Control-y>',app.redo);app.bind('<Control-Shift-Z>',app.redo)
    app.bind('<Control-KeyPress>',app.history_key)
    for widget in (app.e1,app.e2,app.cv):
        widget.bind('<Control-KeyPress>',app.history_key)
    app.bind('<Left>',lambda e:app.skip(-5,e));app.bind('<Right>',lambda e:app.skip(5,e));app.bind('<Shift-Left>',lambda e:app.skip(-15,e));app.bind('<Shift-Right>',lambda e:app.skip(15,e));app.bind('<Control-Up>',shortcut(lambda:app.reorder(-1),True));app.bind('<Control-Down>',shortcut(lambda:app.reorder(1),True))
    app.bind('<Configure>',lambda e:resize_name(app,e))
    update_fields(app)

def resize_name(app,e=None):
    if not hasattr(app,'name_label') or (e and e.widget is not app):return
    if 0<=app.sel<len(app.clips):
        w=max(180,app.name_label.master.winfo_width()-4)
        if not hasattr(app,'clip_font'):app.clip_font=tkfont.Font(app,font=('Segoe UI Semibold',11))
        name=elide(app.clips[app.sel].name,w,app.clip_font)
        if app.clip_name.get()!=name:app.clip_name.set(name)

def elide(text,pixels,font):
    if font.measure(text)<=pixels:return text
    lo,hi=0,len(text)
    while lo<hi:
        mid=(lo+hi+1)//2
        if font.measure(text[:mid]+'…')<=pixels:lo=mid
        else:hi=mid-1
    return text[:lo]+'…' if lo else ''

def update_fields(app):
    if 0<=app.sel<len(app.clips):
        c=app.clips[app.sel];app.start.set(tc(c.start/c.rate,True));app.end.set(tc(c.end/c.rate,True));app.clip_name.set(c.name)
        app.info.set(tr(f'{c.codec.upper()}  ·  {c.rate/1000:g} kHz  ·  {c.channels} ch',f'{c.codec.upper()}  ·  {c.rate/1000:g} кГц  ·  {c.channels} кан.')+(tr(f'  ·  {c.bits} bit',f'  ·  {c.bits} біт') if c.bits else '')+tr(f'  ·  Original {tc(c.duration,True)}',f'  ·  Оригінал {tc(c.duration,True)}'))
        app.clip_length.configure(text=tc(c.length,True));resize_name(app)
    else:
        app.start.set('00:00.000');app.end.set('00:00.000');app.clip_name.set(tr('Select a track on the timeline','Оберіть трек на доріжці'));app.info.set(tr('Start and end of the selection','Час початку й кінця фрагмента'));app.clip_length.configure(text='—')
    update_actions(app)

def update_actions(app):
    if not hasattr(app,'export_clip_btn'):return
    selected=0<=app.sel<len(app.clips) and not app.busy;has=bool(app.clips) and not app.busy
    app.clear_btn.configure(state='normal' if has else 'disabled')
    app.enqueue_btn.configure(state='normal' if selected else 'disabled')
    if app.player and app.player.window:app.player.window.refresh()
    for widget,enabled in ((app.undo_btn,bool(app.undo_stack) and not app.busy),(app.redo_btn,bool(app.redo_stack) and not app.busy),(app.add,not app.busy),(app.link_btn,not app.busy),(app.open_btn,not app.busy),(app.settings_btn,not app.busy),(app.folder_btn,not app.busy),(app.history_btn,not app.busy),(app.save_btn,has),(app.play_btn,has),(app.export_all_btn,has),(app.up_btn,selected and app.sel>0),(app.down_btn,selected and app.sel<len(app.clips)-1),(app.remove_btn,selected),(app.apply_btn,selected),(app.reset_btn,selected),(app.listen_btn,selected),(app.export_clip_btn,selected),(app.e1,selected),(app.e2,selected),(app.stop_btn,app.proc is not None)):
        widget.configure(state='normal' if enabled else 'disabled')

    if app.player and app.player.proc:app.stop_btn.configure(state='normal')

def draw(app):
    if not hasattr(app,'cv'):return
    light=prefs.theme=='light'
    ca=app.cv;ca.delete('all');w=max(400,ca.winfo_width());h=max(80,ca.winfo_height());seg=app.segments();width=max(w,seg[-1][2]+24 if seg else w)
    ca.configure(scrollregion=(0,0,width,h));dur=sum(c.length for c in app.clips);app.total.configure(text=tc(dur,True));app.count.configure(text=tr(f'Tracks: {len(app.clips)}',f'Треків: {len(app.clips)}'))
    ca.create_rectangle(0,0,width,34,fill=RULER,outline='');ca.create_line(0,34,width,34,fill=GRID)
    tick=next((v for v in [1,2,5,10,15,30,60,120,300,600,1800,3600] if v*app.scale>=76),7200)
    display=dur if seg else max(60,(width-40)/app.scale)
    for t in range(0,int(display)+tick,tick):
        x=20+t*app.scale
        if x>width:break
        ca.create_line(x,24,x,h,fill=GRID);ca.create_text(x+4,12,text=tc(t),anchor='w',fill=SECONDARY if light else '#C7D7D9',font=(MONO,9))
        if tick*app.scale>65:
            for i in (1,2,3):
                xx=x+i*tick*app.scale/4
                if xx<width:ca.create_line(xx,28,xx,34,fill='#5D7075')
    if not seg:
        cx=w/2;cy=(h+34)/2
        if h>=152:
            for i,hh in enumerate([12,24,36,22,14]):ca.create_line(cx-20+i*10,cy-30-hh/2,cx-20+i*10,cy-30+hh/2,fill=HANDLE,width=3,capstyle='round')
            ca.create_text(cx,cy+5,text=tr('Drop audio or ZIP here','Перетягніть аудіо або ZIP сюди'),fill=INK if light else '#E9F1F1',font=('Segoe UI Semibold',15))
            ca.create_text(cx,cy+32,text=tr('Sort tracks by number before importing a ZIP','ZIP відкриє вікно сортування треків за номером'),fill=SECONDARY if light else '#B8CCCE',font=(FONT,10))
        else:
            ca.create_text(cx,cy-10,text=tr('Drop audio or ZIP here','Перетягніть аудіо або ZIP сюди'),fill=INK if light else '#E9F1F1',font=('Segoe UI Semibold',13))
            ca.create_text(cx,cy+15,text=tr('Choose track order before importing','ZIP відкриє вікно сортування треків'),fill=SECONDARY if light else '#B8CCCE',font=(FONT,10))
        app.playhead();update_actions(app);return
    y0=46;y1=h-16;m=(y0+y1)/2+4
    if not hasattr(app,'wave_label_font'):app.wave_label_font=tkfont.Font(font=('Segoe UI Semibold',10));app.wave_time_font=tkfont.Font(font=(MONO,9))
    label_font=app.wave_label_font;time_font=app.wave_time_font
    for i,a,b in seg:
        c=app.clips[i];selected=i==app.sel;col=ACTIVE_CLIP if selected else CLIP;edge=HANDLE if selected else CLIP_EDGE
        # One pixel seam distinguishes adjacent files without moving the time axis.
        right=max(a+1,b-1);ca.create_rectangle(a,y0,right,y1,fill=col,outline=edge,width=2 if selected else 1);ca.create_line(a+1,m,right-1,m,fill=('#6DA69F' if selected else '#90ABB7') if light else ('#6C9993' if selected else '#647D84'))
        if c.peaks and b-a>10:
            l=len(c.peaks);p=max(0,min(l-1,int(c.start/c.samples*l)));q=max(p+1,min(l,math.ceil(c.end/c.samples*l)));n=min(max(1,int((b-a)/2.1)),max(24,min(1000,32000//max(1,len(seg)))));amp=max(5,(y1-y0)/2-23)
            for k in range(n):
                j=int(p+(q-p)*k/n);j2=max(j+1,int(p+(q-p)*(k+1)/n));v=max(c.peaks[j:min(j2,l)],default=0);x=a+4+(b-a-8)*k/n;ca.create_line(x,m-v*amp,x,m+v*amp,fill=ACTIVE_WAVE if selected else WAVE)
        if b-a>42:
            name=elide(c.name,b-a-20,label_font)
            if name:ca.create_text(a+10,y0+14,text=name,anchor='w',fill=INK if light else '#F0F8F7',font=label_font)
            tm=tc(c.length,True)
            if time_font.measure(tm)<b-a-20:ca.create_text(a+10,y1-13,text=tm,anchor='w',fill=('#175A50' if selected else '#395968') if light else ('#DAEBE8' if selected else '#C1D2D5'),font=time_font)
    # Handles above every clip ensure both edges stay visible at shared seams.
    for i,a,b in seg:
        if i!=app.sel:continue
        for x in (a,b):
            ca.create_rectangle(x-3,y0,x+3,y1,fill=HANDLE,outline='');grip_y=(y0+y1)/2
            for dy in (-4,2):ca.create_line(x-1,grip_y+dy,x+1,grip_y+dy,fill=SURFACE if light else '#22564F',width=1)
    app.playhead();update_actions(app)
