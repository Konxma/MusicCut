"""MusicCut desktop presentation. Design: dark audio editor."""
import tkinter as tk
from tkinter import ttk
import tkinter.font as tkfont
import math
from engine import tc

# Shared roles. Only the selected audio and primary commands carry the accent.
BG='#090A0C'; SURFACE='#131518'; RAISED='#21252A'; LINE='#30363C'
INK='#F3F5F7'; SECONDARY='#B2BDC6'; MUTED='#96A2AF'
ACCENT='#65E4C5'; ACCENT_HOVER='#86F3D7'; SELECTED='#184D44'; FOCUS='#54D6BB'
TIMELINE='#0D1014'; RULER='#181D22'; GRID='#262F37'; CLIP='#293640'
CLIP_EDGE='#52666D'; WAVE='#9DB3B8'; ACTIVE_CLIP='#22564F'; ACTIVE_WAVE='#A5E4D8'; HANDLE='#63D3BE'
FONT='Segoe UI'; MONO='Consolas'

def dark_title(window):
    import ctypes
    def apply():
        try:
            hwnd=ctypes.c_void_p(ctypes.windll.user32.GetParent(ctypes.c_void_p(window.winfo_id())))
            enabled=ctypes.c_int(1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(enabled),4)
        except (AttributeError, OSError, ValueError, tk.TclError):
            pass
    window.bind('<Map>',lambda e: apply() if e.widget is window else None,add='+')

def theme(app):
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
    ttk.Label(stack,text='Audio editor',style='Meta.TLabel').pack(anchor='w')
    edits=ttk.Frame(top);edits.pack(side='left',padx=(16,0));app.undo_btn=button(edits,'Undo · Ctrl+Z',app.undo,'Quiet.TButton');app.undo_btn.pack(side='left');app.redo_btn=button(edits,'Redo · Ctrl+Y',app.redo,'Quiet.TButton');app.redo_btn.pack(side='left',padx=(4,0))
    app.settings_btn=button(top,'FFmpeg settings',app.configure_ffmpeg,'Quiet.TButton');app.settings_btn.pack(side='right')
    app.save_btn=button(top,'Save project',app.save_project,'Quiet.TButton');app.save_btn.pack(side='right',padx=(0,8))
    app.open_btn=button(top,'Open project',app.open_project,'Quiet.TButton');app.open_btn.pack(side='right')
    line(app)

    # Compact tool row: import, transport and export are in one reading order.
    controls=ttk.Frame(app,padding=(24,12));controls.pack(fill='x')
    app.add=button(controls,'Add tracks / ZIP',app.import_files,'Primary.TButton');app.add.pack(side='left')
    tk.Frame(controls,bg=LINE,width=1,height=28).pack(side='left',padx=12)
    app.play_btn=button(controls,'Play timeline',app.play_timeline);app.play_btn.pack(side='left')
    app.stop_btn=button(controls,'Stop',app.stop);app.stop_btn.pack(side='left',padx=(8,0))
    app.export_all_btn=button(controls,'Export mix',lambda:app.export_dialog(False),'Primary.TButton');app.export_all_btn.pack(side='right')
    app.total=ttk.Label(controls,text='00:00.000',style='Time.TLabel');app.total.pack(side='right',padx=(8,16))
    app.count=ttk.Label(controls,text='Tracks: 0',style='Meta.TLabel');app.count.pack(side='right')

    # Reserve the footer before the resizable content so it never clips at the minimum size.
    footer=ttk.Frame(app,padding=(24,8));footer.pack(side='bottom',fill='x');ttk.Label(footer,textvariable=app.status,style='Meta.TLabel').pack(side='left');ttk.Label(footer,text='Originals stay intact  ·  MP3 / WAV / FLAC',style='Meta.TLabel').pack(side='right')
    line(app,side='bottom')

    # The waveform is the signature content. All surrounding chrome stays quiet.
    main=ttk.Frame(app,style='Page.TFrame',padding=(24,12,24,12));main.pack(fill='both',expand=True);main.columnconfigure(0,weight=1);main.rowconfigure(0,weight=1)
    tl=tk.Frame(main,bg=SURFACE,highlightbackground=LINE,highlightthickness=1);tl.grid(row=0,column=0,sticky='nsew');tl.columnconfigure(0,weight=1);tl.rowconfigure(1,weight=1)
    heading=ttk.Frame(tl,padding=(16,8));heading.grid(row=0,column=0,sticky='ew')
    ttk.Label(heading,text='Timeline',style='Section.TLabel').pack(side='left')
    app.position_label=ttk.Label(heading,text='Position 00:00.000',style='SmallTime.TLabel');app.position_label.pack(side='right')
    app.cv=tk.Canvas(tl,bg=TIMELINE,height=110,highlightthickness=0,cursor='arrow');app.cv.grid(row=1,column=0,sticky='nsew',padx=12)
    scroll=ttk.Scrollbar(tl,orient='horizontal',command=app.cv.xview);scroll.grid(row=2,column=0,sticky='ew',padx=12)
    app.cv.configure(xscrollcommand=scroll.set)
    app.cv.bind('<Configure>',lambda e:app.draw());app.cv.bind('<Button-1>',app.press);app.cv.bind('<B1-Motion>',app.move);app.cv.bind('<ButtonRelease-1>',app.release);app.cv.bind('<Motion>',app.hover);app.cv.bind('<MouseWheel>',lambda e:app.cv.xview_scroll(-int(e.delta/120)*3,'units'))
    zoom=ttk.Frame(tl,padding=(16,4));zoom.grid(row=3,column=0,sticky='ew')
    ttk.Label(zoom,text='Zoom',style='Meta.TLabel').pack(side='left');app.z=tk.DoubleVar(value=app.scale)
    ttk.Scale(zoom,from_=0.03,to=50,variable=app.z,command=app.zoom,length=132).pack(side='left',padx=8)
    button(zoom,'Fit',app.fit,'Quiet.TButton').pack(side='left')
    app.zoom_bar=zoom
    for widget in (zoom,*zoom.winfo_children()):
        widget.bind('<MouseWheel>',app.wheel_zoom)
    ttk.Label(zoom,text='Scroll over Zoom · Drag to seek · Drag edges to trim',style='Meta.TLabel').pack(side='right')

    # One integrated lower work area, not a collection of unrelated cards.
    lower=tk.Frame(main,bg=SURFACE,highlightbackground=LINE,highlightthickness=1);lower.grid(row=1,column=0,sticky='ew',pady=(12,0))
    lower.columnconfigure(0,weight=5,uniform='panes');lower.columnconfigure(2,weight=4,uniform='panes')
    ls=ttk.Frame(lower,padding=(16,12));ls.grid(row=0,column=0,sticky='nsew')
    tk.Frame(lower,bg=LINE,width=1).grid(row=0,column=1,sticky='ns')
    ed=ttk.Frame(lower,padding=(16,12));ed.grid(row=0,column=2,sticky='nsew')
    h=ttk.Frame(ls);h.pack(fill='x',pady=(0,8));ttk.Label(h,text='Tracks',style='Section.TLabel').pack(side='left');ttk.Label(h,text='Drag to reorder',style='Meta.TLabel').pack(side='right')
    table=ttk.Frame(ls);table.pack(fill='both',expand=True)
    app.tree=ttk.Treeview(table,columns=('name','time','format'),show='headings',height=3,selectmode='browse')
    app.tree.heading('name',text='Title',anchor='w');app.tree.heading('time',text='Duration',anchor='e');app.tree.heading('format',text='Format',anchor='w')
    app.tree.column('name',width=192,minwidth=105,stretch=True);app.tree.column('time',width=98,minwidth=90,stretch=False,anchor='e');app.tree.column('format',width=140,minwidth=100,stretch=False,anchor='w')
    vs=ttk.Scrollbar(table,orient='vertical',command=app.tree.yview);vs.pack(side='right',fill='y');app.tree.configure(yscrollcommand=vs.set);app.tree.pack(side='left',fill='both',expand=True);app.tree.bind('<<TreeviewSelect>>',app.tree_select)
    app.tree.bind('<ButtonPress-1>',app.row_press);app.tree.bind('<B1-Motion>',app.row_motion);app.tree.bind('<ButtonRelease-1>',app.row_release)
    order=ttk.Frame(ls);order.pack(fill='x',pady=(8,0));app.up_btn=button(order,'Move up',lambda:app.reorder(-1));app.up_btn.pack(side='left');app.down_btn=button(order,'Move down',lambda:app.reorder(1));app.down_btn.pack(side='left',padx=8);app.remove_btn=button(order,'Remove',app.remove,'Danger.TButton');app.remove_btn.pack(side='right')

    eh=ttk.Frame(ed);eh.pack(fill='x');ttk.Label(eh,text='Trim track',style='Section.TLabel').pack(side='left');app.clip_length=ttk.Label(eh,text='—',style='SmallTime.TLabel');app.clip_length.pack(side='right')
    app.clip_name=tk.StringVar(value='Select a track');app.info=tk.StringVar(value='');app.name_label=ttk.Label(ed,textvariable=app.clip_name,font=('Segoe UI Semibold',11));app.name_label.pack(anchor='w',pady=(8,2));ttk.Label(ed,textvariable=app.info,style='Meta.TLabel').pack(anchor='w')
    form=ttk.Frame(ed);form.pack(fill='x',pady=(10,0));form.columnconfigure(0,weight=1,uniform='times');form.columnconfigure(1,weight=1,uniform='times')
    app.start=tk.StringVar(value='00:00.000');app.end=tk.StringVar(value='00:00.000')
    ttk.Label(form,text='Start',style='Meta.TLabel').grid(row=0,column=0,sticky='w',pady=(0,4));ttk.Label(form,text='End',style='Meta.TLabel').grid(row=0,column=1,sticky='w',padx=(8,0),pady=(0,4))
    app.e1=ttk.Entry(form,textvariable=app.start,width=12);app.e1.grid(row=1,column=0,sticky='ew');app.e2=ttk.Entry(form,textvariable=app.end,width=12);app.e2.grid(row=1,column=1,sticky='ew',padx=(8,0));app.e1.bind('<Return>',lambda e:app.bounds());app.e2.bind('<Return>',lambda e:app.bounds())
    row=ttk.Frame(ed);row.pack(fill='x',pady=(8,0));app.apply_btn=button(row,'Apply',app.bounds,'Primary.TButton');app.apply_btn.pack(side='left');app.reset_btn=button(row,'Reset',app.reset);app.reset_btn.pack(side='left',padx=8);app.listen_btn=button(row,'Play',app.play_selected);app.listen_btn.pack(side='right')
    app.export_clip_btn=button(ed,'Export track',lambda:app.export_dialog(True));app.export_clip_btn.pack(fill='x',pady=(8,0))
    def shortcut(action,exclude_entries=False):
        def invoke(e):
            if app.shortcut_allowed(exclude_entries):action();return 'break'
        return invoke
    app.bind('<Control-o>',shortcut(app.import_files));app.bind('<Control-s>',shortcut(app.save_project));app.bind('<Control-Shift-O>',shortcut(app.open_project));app.bind('<space>',app.space);app.bind('<Delete>',shortcut(app.remove,True));app.bind('<Control-z>',app.undo);app.bind('<Control-y>',app.redo);app.bind('<Control-Shift-Z>',app.redo)
    app.bind('<Left>',lambda e:app.skip(-5,e));app.bind('<Right>',lambda e:app.skip(5,e));app.bind('<Shift-Left>',lambda e:app.skip(-15,e));app.bind('<Shift-Right>',lambda e:app.skip(15,e));app.bind('<Control-Up>',shortcut(lambda:app.reorder(-1),True));app.bind('<Control-Down>',shortcut(lambda:app.reorder(1),True))
    app.bind('<Configure>',lambda e:resize_name(app,e),add='+')
    update_fields(app)

def resize_name(app,e=None):
    if not hasattr(app,'name_label') or (e and e.widget is not app):return
    if 0<=app.sel<len(app.clips):
        w=max(180,app.name_label.master.winfo_width()-4)
        app.clip_name.set(elide(app.clips[app.sel].name,w,tkfont.Font(font=('Segoe UI Semibold',11))))

def elide(text,pixels,font):
    if font.measure(text)<=pixels:return text
    while text and font.measure(text+'…')>pixels:text=text[:-1]
    return text+'…' if text else ''

def update_fields(app):
    if 0<=app.sel<len(app.clips):
        c=app.clips[app.sel];app.start.set(tc(c.start/c.rate,True));app.end.set(tc(c.end/c.rate,True));app.clip_name.set(c.name)
        app.info.set(f'{c.codec.upper()}  ·  {c.rate/1000:g} kHz  ·  {c.channels} ch'+(f'  ·  {c.bits} bit' if c.bits else '')+f'  ·  Original {tc(c.duration)}')
        app.clip_length.configure(text=tc(c.length,True));resize_name(app)
    else:
        app.start.set('00:00.000');app.end.set('00:00.000');app.clip_name.set('Select a track on the timeline');app.info.set('Start and end of the selection');app.clip_length.configure(text='—')
    update_actions(app)

def update_actions(app):
    if not hasattr(app,'export_clip_btn'):return
    selected=0<=app.sel<len(app.clips) and not app.busy;has=bool(app.clips) and not app.busy
    for widget,enabled in ((app.undo_btn,bool(app.undo_stack) and not app.busy),(app.redo_btn,bool(app.redo_stack) and not app.busy),(app.add,not app.busy),(app.open_btn,not app.busy),(app.settings_btn,not app.busy),(app.save_btn,has),(app.play_btn,has),(app.export_all_btn,has),(app.up_btn,selected and app.sel>0),(app.down_btn,selected and app.sel<len(app.clips)-1),(app.remove_btn,selected),(app.apply_btn,selected),(app.reset_btn,selected),(app.listen_btn,selected),(app.export_clip_btn,selected),(app.e1,selected),(app.e2,selected),(app.stop_btn,app.proc is not None)):
        widget.configure(state='normal' if enabled else 'disabled')

def draw(app):
    if not hasattr(app,'cv'):return
    ca=app.cv;ca.delete('all');w=max(400,ca.winfo_width());h=max(80,ca.winfo_height());seg=app.segments();width=max(w,seg[-1][2]+24 if seg else w)
    ca.configure(scrollregion=(0,0,width,h));dur=sum(c.length for c in app.clips);app.total.configure(text=tc(dur,True));app.count.configure(text=f'Tracks: {len(app.clips)}')
    ca.create_rectangle(0,0,width,34,fill=RULER,outline='');ca.create_line(0,34,width,34,fill=GRID)
    tick=next((v for v in [1,2,5,10,15,30,60,120,300,600,1800,3600] if v*app.scale>=76),7200)
    display=dur if seg else max(60,(width-40)/app.scale)
    for t in range(0,int(display)+tick,tick):
        x=20+t*app.scale
        if x>width:break
        ca.create_line(x,24,x,h,fill=GRID);ca.create_text(x+4,12,text=tc(t),anchor='w',fill='#C7D7D9',font=(MONO,9))
        if tick*app.scale>65:
            for i in (1,2,3):
                xx=x+i*tick*app.scale/4
                if xx<width:ca.create_line(xx,28,xx,34,fill='#5D7075')
    if not seg:
        cx=w/2;cy=(h+34)/2
        if h>=152:
            for i,hh in enumerate([12,24,36,22,14]):ca.create_line(cx-20+i*10,cy-30-hh/2,cx-20+i*10,cy-30+hh/2,fill=HANDLE,width=3,capstyle='round')
            ca.create_text(cx,cy+5,text='Drop audio or ZIP here',fill='#E9F1F1',font=('Segoe UI Semibold',15))
            ca.create_text(cx,cy+32,text='Sort tracks by number before importing a ZIP',fill='#B8CCCE',font=(FONT,10))
        else:
            ca.create_text(cx,cy-10,text='Drop audio or ZIP here',fill='#E9F1F1',font=('Segoe UI Semibold',13))
            ca.create_text(cx,cy+15,text='Choose track order before importing',fill='#B8CCCE',font=(FONT,10))
        app.playhead();update_actions(app);return
    y0=46;y1=h-16;m=(y0+y1)/2+4
    if not hasattr(app,'wave_label_font'):app.wave_label_font=tkfont.Font(font=('Segoe UI Semibold',10));app.wave_time_font=tkfont.Font(font=(MONO,9))
    label_font=app.wave_label_font;time_font=app.wave_time_font
    for i,a,b in seg:
        c=app.clips[i];selected=i==app.sel;col=ACTIVE_CLIP if selected else CLIP;edge=HANDLE if selected else CLIP_EDGE
        # One pixel seam distinguishes adjacent files without moving the time axis.
        right=max(a+1,b-1);ca.create_rectangle(a,y0,right,y1,fill=col,outline=edge,width=2 if selected else 1);ca.create_line(a+1,m,right-1,m,fill='#6C9993' if selected else '#647D84')
        if c.peaks and b-a>10:
            l=len(c.peaks);p=max(0,min(l-1,int(c.start/c.samples*l)));q=max(p+1,min(l,math.ceil(c.end/c.samples*l)));n=min(max(1,int((b-a)/2.1)),1000);amp=max(5,(y1-y0)/2-23)
            for k in range(n):
                j=int(p+(q-p)*k/n);j2=max(j+1,int(p+(q-p)*(k+1)/n));v=max(c.peaks[j:min(j2,l)],default=0);x=a+4+(b-a-8)*k/n;ca.create_line(x,m-v*amp,x,m+v*amp,fill=ACTIVE_WAVE if selected else WAVE)
        if b-a>42:
            name=elide(c.name,b-a-20,label_font)
            if name:ca.create_text(a+10,y0+14,text=name,anchor='w',fill='#F0F8F7',font=label_font)
            tm=tc(c.length,True)
            if time_font.measure(tm)<b-a-20:ca.create_text(a+10,y1-13,text=tm,anchor='w',fill='#DAEBE8' if selected else '#C1D2D5',font=time_font)
    # Handles above every clip ensure both edges stay visible at shared seams.
    for i,a,b in seg:
        if i!=app.sel:continue
        for x in (a,b):
            ca.create_rectangle(x-3,y0,x+3,y1,fill=HANDLE,outline='');grip_y=(y0+y1)/2
            for dy in (-4,2):ca.create_line(x-1,grip_y+dy,x+1,grip_y+dy,fill='#22564F',width=1)
    app.playhead();update_actions(app)
