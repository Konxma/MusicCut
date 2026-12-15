from engine import *
import ui
from archive_import import scan_inputs, materialize_ordered, AUDIO_SUFFIXES
from zip_picker import ZipOrderDialog
from windows_drop import WindowsDrop
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import threading,time,tempfile
from dataclasses import replace

AUDIO_GLOB=' '.join('*'+s for s in sorted(AUDIO_SUFFIXES))
FORMATS=[('Audio files and ZIP',AUDIO_GLOB+' *.zip'),('ZIP archives','*.zip'),('Audio files',AUDIO_GLOB),('All files','*.*')]

class App(tk.Tk):
    def __init__(self):
        super().__init__();self.title('MusicCut 1.5 — Audio editor');self.geometry('1200x780');self.minsize(960,720);self.configure(bg=ui.BG)
        self.bin=find_tools();self.clips=[];self.sel=-1;self.busy=False;self.scale=5;self.drag=None;self.proc=None;self.queue=[];self.playing=None
        # A cursor is independent of playback. Clip object identity keeps it attached during a reorder.
        self.cursor=None;self.play_mode='single';self.scrub=None;self.trim_before=None;self.row_drag=None;self.row_scroll_job=None;self.undo_stack=[];self.redo_stack=[]
        self.sort_dialog=None;self.status=tk.StringVar(value='Ready' if self.bin else 'Set up FFmpeg');self.build();self.draw();self._tick_job=self.after(70,self.tick);self.protocol('WM_DELETE_WINDOW',self.close)
        self.drop=WindowsDrop(self,self.import_selected)
    def build(self):
        ui.build(self)
    def configure_ffmpeg(self):
        p=filedialog.askdirectory(title='Folder containing ffmpeg.exe, ffprobe.exe and ffplay.exe')
        if not p:return
        p=Path(p);p=p/'bin' if (p/'bin'/'ffmpeg.exe').exists() else p
        if not all((p/(n+'.exe')).is_file() for n in ('ffmpeg','ffprobe','ffplay')):messagebox.showerror('FFmpeg','Could not find all three executables.');return
        self.bin=p
        try:(BASE/'settings.json').write_text(json.dumps({'ffmpeg_dir':str(p)},ensure_ascii=False),'utf-8')
        except OSError:pass
        self.status.set('FFmpeg configured')
    def ensure(self):
        if not self.bin:self.configure_ffmpeg()
        return self.bin is not None
    def import_files(self):
        if self.busy or not self.ensure():return
        paths=filedialog.askopenfilenames(title='Add audio files or ZIP',filetypes=FORMATS)
        if paths:self.import_selected(paths)
    def import_selected(self,paths):
        if self.busy:self.status.set('Wait for the current import or export to finish');return
        if self.sort_dialog is not None:
            self.sort_dialog.lift();return
        if not paths or not self.ensure():return
        if not any(Path(p).suffix.lower()=='.zip' for p in paths):self.import_paths([(p,None) for p in paths]);return
        self.stop();self.status.set('Checking ZIP…');self.update_idletasks()
        items,warnings=scan_inputs(paths)
        if not items:
            self.status.set('No usable tracks in ZIP');messagebox.showwarning('Import ZIP','\n\n'.join(warnings) or 'No audio files found');return
        def confirmed(ordered,notes):
            self.sort_dialog=None;self.import_paths([],archive_tracks=ordered,initial_errors=notes)
        def cancelled():
            self.sort_dialog=None;self.status.set('ZIP import canceled')
        self.sort_dialog=ZipOrderDialog(self,items,warnings,confirmed,cancelled);self.status.set('Choose track order before importing')
    def import_paths(self,paths,replacing=False,archive_tracks=None,initial_errors=()):
        if self.busy or not self.ensure():return
        self.stop();self.busy=True;self.add.configure(state='disabled');self.status.set('Extracting audio from ZIP…' if archive_tracks is not None else 'Analyzing audio and building waveforms…');ui.update_actions(self)
        def work():
            result=[];errors=list(initial_errors);jobs=list(paths)
            if archive_tracks is not None:
                extracted,notes=materialize_ordered(archive_tracks);errors.extend(notes);jobs.extend((p,None) for p in extracted)
                self.after(0,lambda:self.status.set('Analyzing audio and building waveforms…'))
            for p,bounds in jobs:
                try:
                    c=probe(self.bin,p)
                    if bounds:c.start=max(0,min(c.samples-1,int(bounds[0])));c.end=max(c.start+1,min(c.samples,int(bounds[1])))
                    try:c.peaks=waveform(self.bin,c)
                    except Exception:pass
                    result.append(c)
                except Exception as e:errors.append(f'{Path(p).name}: {e}')
            self.after(0,lambda:self.finish_import(result,errors,replacing))
        threading.Thread(target=work,daemon=True).start()
    def finish_import(self,r,e,replacing):
        self.busy=False;self.add.configure(state='normal');first=0 if replacing else len(self.clips)
        if r:self.remember()
        if replacing and r:self.clips=r
        else:self.clips.extend(r)
        if r:self.sel=min(first,len(self.clips)-1);self.cursor=(self.clips[self.sel],0.0)
        elif not self.clips:self.sel=-1;self.cursor=None
        self.refresh();self.fit();self.status.set(f'Added: {len(r)} · Total: {len(self.clips)}')
        if e:messagebox.showwarning('Import','\n\n'.join(e))
    def refresh(self):
        for i in self.tree.get_children():self.tree.delete(i)
        for i,c in enumerate(self.clips):self.tree.insert('','end',iid=str(i),values=(c.name,tc(c.length,True),f'{"PCM" if c.codec.startswith("pcm_") else c.codec.upper()} · {c.rate/1000:g} kHz'))
        if self.sel>=0:self.tree.selection_set(str(self.sel));self.tree.see(str(self.sel))
        self.fields();self.draw()
    def fields(self):
        ui.update_fields(self)
    def tree_select(self,e=None):
        s=self.tree.selection()
        if s and int(s[0])!=self.sel:self.sel=int(s[0]);self.fields();self.draw()
    def select(self,i):
        if not 0<=i<len(self.clips):return
        self.sel=i;self.tree.selection_set(str(i));self.tree.see(str(i));self.fields();self.draw()
    def clip_index(self,clip):
        return next((i for i,c in enumerate(self.clips) if c is clip),-1)
    def snapshot(self):
        pos=self.position();index=self.clip_index(pos[0]) if pos else -1
        return ([replace(c) for c in self.clips],self.sel,index,pos[1] if pos else 0.0)
    def remember(self,state=None):
        self.undo_stack.append(state if state is not None else self.snapshot());self.undo_stack=self.undo_stack[-100:];self.redo_stack.clear();ui.update_actions(self)
    def restore(self,state):
        clips,sel,cursor_index,offset=state;self.stop();self.clips=[replace(c) for c in clips];self.sel=min(sel,len(self.clips)-1);self.cursor=(self.clips[cursor_index],min(self.clips[cursor_index].length,offset)) if 0<=cursor_index<len(self.clips) else None;self.refresh()
    def undo(self,e=None):
        if self.busy or self.sort_dialog is not None or self.drag or self.row_drag or not self.undo_stack:return 'break'
        self.redo_stack.append(self.snapshot());self.restore(self.undo_stack.pop());self.status.set('Undone');ui.update_actions(self);return 'break'
    def redo(self,e=None):
        if self.busy or self.sort_dialog is not None or self.drag or self.row_drag or not self.redo_stack:return 'break'
        self.undo_stack.append(self.snapshot());self.restore(self.redo_stack.pop());self.status.set('Redone');ui.update_actions(self);return 'break'
    def bounds(self):
        if self.sel<0 or self.busy:return
        c=self.clips[self.sel]
        try:
            # Preserve exact sample index when the corresponding displayed field has not changed.
            a=c.start if self.start.get()==tc(c.start/c.rate,True) else round(seconds(self.start.get())*c.rate);b=c.end if self.end.get()==tc(c.end/c.rate,True) else round(seconds(self.end.get())*c.rate)
            if b>c.samples and b-c.samples<=math.ceil(c.rate/1000):b=c.samples
            if not 0<=a<b<=c.samples:raise ValueError('Start and end must be within the track. Start must be earlier than end.')
        except ValueError as e:messagebox.showerror('Trim range',str(e));return
        if (a,b)==(c.start,c.end):return
        self.remember();self.stop();absolute=c.start/c.rate+self.cursor[1] if self.cursor and self.cursor[0] is c else a/c.rate;c.start,c.end=a,b;self.cursor=(c,max(0.0,min(c.length,absolute-c.start/c.rate)));self.refresh();self.status.set(f'Trimmed to {tc(c.length,True)}')
    def reset(self):
        if self.sel<0 or self.busy:return
        c=self.clips[self.sel]
        if c.start==0 and c.end==c.samples:return
        self.remember();self.stop();c.start=0;c.end=c.samples;self.cursor=(c,0.0);self.refresh();self.status.set('Full track restored')
    def remove(self):
        if self.sel<0 or self.busy:return
        self.remember();self.stop();removed=self.clips.pop(self.sel);self.sel=min(self.sel,len(self.clips)-1)
        if self.cursor and self.cursor[0] is removed:self.cursor=(self.clips[self.sel],0.0) if self.sel>=0 else None
        self.refresh();self.status.set('Removed from project. Original unchanged.')
    def reorder(self,d):
        self.move_clip(self.sel,self.sel+d)
    def move_clip(self,a,b):
        if self.busy or not 0<=a<len(self.clips) or not 0<=b<len(self.clips) or a==b:return False
        self.remember();item=self.clips.pop(a);self.clips.insert(b,item);self.sel=b
        # Do not restart the sound: the active clip remains the same object, and its next clips follow the new order.
        if self.playing and self.play_mode=='all':
            active_index=self.clip_index(self.playing[0]);self.queue=self.clips[active_index+1:] if active_index>=0 else []
        self.refresh();self.status.set(f'Moved to position {b+1}');return True
    def row_press(self,e):
        if self.busy:return
        row=self.tree.identify_row(e.y)
        if not row or self.tree.identify_region(e.x,e.y)!='cell':self.row_drag=None;return
        self.row_drag={'iid':row,'source':int(row),'y0':e.y,'y':e.y,'active':False}
    def row_motion(self,e):
        d=self.row_drag
        if not d:return
        d['y']=e.y
        if not d['active'] and abs(e.y-d['y0'])<6:return
        if not d['active']:
            d['active']=True;self.tree.configure(cursor='fleur');self.row_scroll_job=self.after(120,self.row_autoscroll)
        self.row_target();return 'break'
    def row_target(self):
        d=self.row_drag
        if not d or not d['active']:return
        y=max(28,min(self.tree.winfo_height()-3,d['y']));target=self.tree.identify_row(y)
        if not target:
            visible=[i for i in self.tree.get_children() if self.tree.bbox(i)]
            if visible:target=visible[0] if y<=32 else visible[-1]
        if target and target!=d['iid']:
            new=self.tree.index(target);self.tree.move(d['iid'],'',new);self.status.set(f'Moving to position {new+1}')
    def row_autoscroll(self):
        self.row_scroll_job=None;d=self.row_drag
        if not d or not d['active']:return
        if d['y']<42:self.tree.yview_scroll(-1,'units');self.row_target()
        elif d['y']>self.tree.winfo_height()-20:self.tree.yview_scroll(1,'units');self.row_target()
        self.row_scroll_job=self.after(120,self.row_autoscroll)
    def row_release(self,e=None):
        d=self.row_drag;self.row_drag=None
        if self.row_scroll_job is not None:
            self.after_cancel(self.row_scroll_job);self.row_scroll_job=None
        if not d or not d['active']:return
        self.tree.configure(cursor='');target=self.tree.index(d['iid'])
        if not self.move_clip(d['source'],target):self.refresh()
        return 'break'
    def wheel_zoom(self,event):
        if event.delta and self.clips and not self.drag:
            steps=max(-10,min(10,event.delta/120))
            self.zoom(self.scale*1.25**steps)
        return 'break'

    def zoom(self,v):
        width=self.cv.winfo_width()
        left=self.cv.canvasx(0)
        anchor=width/2
        pos=self.position()
        if pos:
            head=20+self.total_position(pos)*self.scale-left
            if 0<=head<=width:
                anchor=head
        seconds_at_anchor=(left+anchor-20)/self.scale
        self.scale=max(.03,min(50,float(v)))
        self.z.set(self.scale)
        self.draw()
        extent=float(self.cv.cget('scrollregion').split()[2])
        self.cv.xview_moveto((20+seconds_at_anchor*self.scale-anchor)/extent)

    def fit(self):
        dur=sum(c.length for c in self.clips)
        if dur:self.scale=max(.03,min(50,(self.cv.winfo_width()-40-3*len(self.clips))/dur));self.z.set(self.scale);self.cv.xview_moveto(0);self.draw()
    def segments(self):
        x=20;res=[]
        for i,c in enumerate(self.clips):w=max(1,c.length*self.scale);res.append((i,x,x+w));x+=w
        return res
    def draw(self):
        ui.draw(self)
    def hover(self,e):
        x=self.cv.canvasx(e.x);self.cv.configure(cursor='sb_h_double_arrow' if e.y>=44 and any(i==self.sel and min(abs(x-a),abs(x-b))<7 for i,a,b in self.segments()) else 'hand2' if self.clips else 'arrow')
    def press(self,e):
        if self.busy or not self.clips:return
        x=self.cv.canvasx(e.x);segments=self.segments()
        # A selected clip's trim handles take priority at adjacent clip seams.
        for i,a,b in segments:
            if e.y>=44 and i==self.sel and min(abs(x-a),abs(x-b))<=8:
                self.trim_before=self.snapshot();self.stop();c=self.clips[i];edge='start' if abs(x-a)<=abs(x-b) else 'end';self.drag=(i,edge,x,c.start,c.end,c.rate/self.scale);return 'break'
        # On either the ruler or waveform, click/drag the playhead. Resume only after release.
        self.scrub=(self.proc is not None,self.play_mode);self.stop();self.seek_canvas(x);return 'break'
    def move(self,e):
        if self.scrub:self.seek_canvas(self.cv.canvasx(e.x));return 'break'
        if not self.drag:return
        i,edge,x,a,b,ratio=self.drag;c=self.clips[i];d=round((self.cv.canvasx(e.x)-x)*ratio)
        if edge=='start':c.start=max(0,min(b-1,a+d))
        else:c.end=max(a+1,min(c.samples,b+d))
        self.fields();self.draw()
    def release(self,e):
        if self.drag:
            i,_,_,a,b,_=self.drag;c=self.clips[i];self.drag=None
            if self.trim_before and (a,b)!=(c.start,c.end):self.remember(self.trim_before)
            self.trim_before=None
            if self.cursor and self.cursor[0] is c:self.cursor=(c,min(c.length,self.cursor[1]))
            self.refresh();return 'break'
        if self.scrub:
            resume,mode=self.scrub;self.scrub=None
            if resume and self.cursor:self.resume_cursor(mode,restart_finished=False)
            return 'break'
    def space(self,e):
        if not self.shortcut_allowed(True):return
        if self.proc:self.stop()
        elif self.cursor:self.resume_cursor(self.play_mode)
        elif self.sel>=0:self.play_selected()
        return 'break'
    def shortcut_allowed(self,exclude_entries=False):
        focus=self.focus_get()
        return not self.busy and self.sort_dialog is None and not self.row_drag and not self.drag and (focus is None or focus.winfo_toplevel() is self) and (not exclude_entries or focus not in (self.e1,self.e2))
    def position(self):
        if self.playing:
            c,started,offset=self.playing
            if self.clip_index(c)>=0:return c,max(0.0,min(c.length,offset+time.monotonic()-started))
        if self.cursor and self.clip_index(self.cursor[0])>=0:return self.cursor[0],max(0.0,min(self.cursor[0].length,self.cursor[1]))
        return None
    def set_cursor(self,clip,offset):
        i=self.clip_index(clip)
        if i<0:return
        self.cursor=(clip,max(0.0,min(clip.length,float(offset))))
        if i!=self.sel:self.select(i)
        else:self.playhead()
    def seek_canvas(self,x):
        seg=self.segments()
        if not seg:return
        x=max(seg[0][1],min(seg[-1][2],x))
        for i,a,b in seg:
            if x<b or i==seg[-1][0]:
                c=self.clips[i];self.set_cursor(c,(x-a)/max(1e-9,b-a)*c.length);return
    def total_position(self,pos=None):
        pos=self.position() if pos is None else pos
        if pos is None:return 0.0
        c,offset=pos;i=self.clip_index(c)
        return sum(x.length for x in self.clips[:i])+offset if i>=0 else 0.0
    def timeline_position(self,seconds):
        if not self.clips:return None
        remaining=max(0,float(seconds))
        for c in self.clips:
            if remaining<c.length:return c,remaining
            remaining-=c.length
        return self.clips[-1],self.clips[-1].length
    def skip(self,delta,e=None):
        if not self.shortcut_allowed(True) or not self.clips:return
        was_playing=self.proc is not None;mode=self.play_mode;pos=self.position();start=self.total_position(pos) if pos else sum(x.length for x in self.clips[:max(0,self.sel)])
        self.stop();target=self.timeline_position(start+delta)
        self.set_cursor(*target)
        if was_playing:self.resume_cursor(mode,restart_finished=False)
        return 'break'
    def play_timeline(self):
        self.start_play(list(range(len(self.clips))),mode='all')
    def play_selected(self):
        if self.sel>=0:self.start_play([self.sel],mode='single')
    def resume_cursor(self,mode,restart_finished=True):
        pos=self.position()
        if not pos:return
        c,offset=pos;i=self.clip_index(c)
        if i<0:return
        if not restart_finished and offset>=c.length and (mode!='all' or i==len(self.clips)-1):self.status.set('End of track');self.playhead();return
        self.start_play(list(range(i,len(self.clips))) if mode=='all' else [i],offset=offset,mode=mode)
    def start_play(self,ids,offset=None,mode=None):
        if self.busy or not ids or not self.ensure():return
        clips=[self.clips[i] for i in ids if 0<=i<len(self.clips)]
        if not clips:return
        pos=self.position();self.stop();self.play_mode=mode or ('all' if len(clips)>1 else 'single')
        if offset is None:
            cursor_index=next((i for i,c in enumerate(clips) if pos and c is pos[0]),-1)
            if cursor_index>=0:clips=clips[cursor_index:];offset=pos[1]
            else:offset=0.0
        # At the end of a clip, continue to the next one when available. If the
        # entire selection finished and Play was pressed, restart that clip.
        if offset>=clips[0].length:
            if len(clips)>1:clips=clips[1:];offset=0.0
            else:offset=0.0
        self.queue=clips[:];self.next_play(max(0,float(offset)))
    def next_play(self,offset=0.0):
        if not self.queue:self.playing=None;self.status.set('Playback finished');self.draw();return
        c=self.queue.pop(0);remaining=c.length-offset
        if remaining<=0:self.cursor=(c,c.length);self.next_play();return
        try:
            self.proc=subprocess.Popen([str(self.bin/'ffplay.exe'),'-v','error','-nodisp','-autoexit','-ss',f'{c.start/c.rate+offset:.9f}','-t',f'{remaining:.9f}',c.path],creationflags=FLAGS,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            self.cursor=(c,offset);self.playing=(c,time.monotonic(),offset);self.status.set('Playing: '+c.name);self.playhead();ui.update_actions(self)
        except OSError as e:self.stop();messagebox.showerror('Playback',str(e))
    def playhead(self):
        self.cv.delete('playhead')
        pos=self.position()
        if pos:
            c,offset=pos;i=self.clip_index(c)
            for j,a,b in self.segments():
                if j==i:
                    x=a+min(1,offset/max(.000001,c.length))*(b-a);self.cv.create_line(x,0,x,self.cv.winfo_height(),fill='#F0F8F7',width=2,tags='playhead');self.cv.create_polygon(x-5,0,x+5,0,x,10,fill='#F0F8F7',outline='',tags='playhead');break
            self.position_label.configure(text=f'Position {tc(self.total_position(pos),True)}  ·  Track {tc(offset,True)}')
        else:self.position_label.configure(text='Position 00:00.000')
    def tick(self):
        if self.proc:
            if self.proc.poll() is not None:
                rc=self.proc.returncode;self.proc=None
                if rc:self.cursor=self.position();self.queue=[];self.playing=None;self.status.set('Playback failed. Check your audio device.');self.draw()
                else:
                    if self.playing:self.cursor=(self.playing[0],self.playing[0].length)
                    self.playing=None;self.next_play()
            else:self.playhead()
        self._tick_job=self.after(70,self.tick)
    def stop(self):
        was_playing=self.proc is not None or bool(self.queue)
        pos=self.position()
        if pos:self.cursor=pos
        self.queue=[];self.playing=None
        if self.proc:
            try:
                self.proc.terminate()
                try:self.proc.wait(timeout=.2)
                except subprocess.TimeoutExpired:self.proc.kill()
            except OSError:pass
            self.proc=None
        self.playhead();ui.update_actions(self)
        if was_playing:self.status.set('Stopped')
    def save_project(self):
        if not self.clips:return
        p=filedialog.asksaveasfilename(defaultextension='.musiccut',filetypes=[('MusicCut','*.musiccut')],title='Save project')
        if p:
            try:Path(p).write_text(json.dumps({'version':1,'clips':[{'path':c.path,'start':c.start,'end':c.end} for c in self.clips]},ensure_ascii=False,indent=2),'utf-8');self.status.set('Project saved')
            except OSError as e:messagebox.showerror('Project',str(e))
    def open_project(self):
        if self.busy:return
        p=filedialog.askopenfilename(filetypes=[('MusicCut','*.musiccut')],title='Open project')
        if p:
            try:
                d=json.loads(Path(p).read_text('utf-8'));paths=[(x['path'],(x['start'],x['end'])) for x in d['clips']]
                if not paths:raise ValueError('Empty project')
                self.import_paths(paths,True)
            except (OSError,ValueError,KeyError,TypeError) as e:messagebox.showerror('Project',str(e))
    def export_dialog(self,selected):
        if self.busy or not self.ensure():return
        cs=[self.clips[self.sel]] if selected and self.sel>=0 else list(self.clips) if not selected else []
        if not cs:messagebox.showinfo('Export','Add and select a track.');return
        self.stop();win=tk.Toplevel(self);ui.dark_title(win);win.title('Export audio');win.configure(bg=ui.SURFACE);win.transient(self);win.resizable(False,False)
        def dismiss():
            if not win.winfo_exists():return
            win.grab_release()
            win.destroy()
            self.lift()
            self.focus_set()
        win.protocol('WM_DELETE_WINDOW',dismiss)
        f=ttk.Frame(win,padding=24);f.pack(fill='both',expand=True);ttk.Label(f,text='Export format',font=('Segoe UI Semibold',16)).pack(anchor='w');ttk.Label(f,text=f'Tracks: {len(cs)}  ·  {tc(sum(c.length for c in cs),True)}',style='Meta.TLabel').pack(anchor='w',pady=(4,16));mode=tk.StringVar(value='mp3' if mp3_ok(cs) else 'wav' if compatible(cs) else '')
        for val,title,desc,ok in [('mp3','MP3 — stream copy','Copies original frames. Cuts are approximate and gaps may occur.' if mp3_ok(cs) else 'Requires MP3 tracks with matching sample rates and channel counts.',mp3_ok(cs)),('wav','WAV — sample-accurate cuts',f'No additional compression · {pcm_codec(cs).replace("pcm_","").upper()} · original sample rate.',compatible(cs)),('flac','FLAC — lossless compression','For integer sources up to 24 bits.',flac_ok(cs)),('copy','Original format — stream copy','Cuts follow audio packet boundaries.',len(cs)==1)]:
            opt=ttk.Frame(f,padding=(0,8));opt.pack(fill='x');rb=ttk.Radiobutton(opt,text=title,variable=mode,value=val);rb.pack(anchor='w');rb.configure(state='normal' if ok else 'disabled');ttk.Label(opt,text=desc,style='Meta.TLabel',wraplength=440).pack(anchor='w',padx=(27,0),pady=(2,0))
        if not compatible(cs):ttk.Label(f,text='Sample rates or channels differ. Export separate WAV files to avoid resampling.',foreground='#F8B974',wraplength=440).pack(anchor='w',pady=8)
        def choose():
            m=mode.get()
            if not compatible(cs) and m!='copy':messagebox.showerror('Incompatible settings','Choose Separate WAVs.',parent=win);return
            ext=Path(cs[0].path).suffix if m=='copy' else '.'+m;stem=Path(cs[0].name).stem+'_cut' if len(cs)==1 else 'MusicCut_mix';p=filedialog.asksaveasfilename(parent=win,initialfile=stem+ext,defaultextension=ext,filetypes=[('Audio file','*'+ext)])
            if not p:
                dismiss();return
            if p and Path(p).suffix.lower()!=ext.lower():
                messagebox.showwarning('Export format',f'This format requires the extension {ext}. Choose the format in the export window.',parent=win)
                return
            if p:dismiss();self.export_jobs([(cs,p,m)])
        def separate():
            folder=filedialog.askdirectory(parent=win,title='Folder for separate WAV files')
            if not folder:return
            jobs=[];used=set()
            for c in cs:
                stem=Path(c.name).stem+'_cut';p=Path(folder)/(stem+'.wav');n=2
                while p.exists() or str(p).lower() in used:p=Path(folder)/(f'{stem}_{n}.wav');n+=1
                used.add(str(p).lower());jobs.append(([c],str(p),'wav'))
            dismiss();self.export_jobs(jobs)
        ui.line(f);row=ttk.Frame(f);row.pack(fill='x',pady=(16,0));export=ttk.Button(row,text='Export',style='Primary.TButton',command=choose);export.pack(side='right');export.configure(state='normal' if compatible(cs) else 'disabled');ttk.Button(row,text='Cancel',command=dismiss).pack(side='right',padx=8)
        if len(cs)>1:ttk.Button(row,text='Separate WAVs',style='TButton' if compatible(cs) else 'Primary.TButton',command=separate).pack(side='left')
        win.bind('<Escape>',lambda e:dismiss());win.update_idletasks();win.geometry(f'+{self.winfo_rootx()+(self.winfo_width()-win.winfo_reqwidth())//2}+{self.winfo_rooty()+(self.winfo_height()-win.winfo_reqheight())//2}')
        if not win.winfo_viewable():win.wait_visibility()
        if not win.winfo_exists():return
        win.grab_set()
        win.lift()
        win.focus_set()
    def export_jobs(self,jobs):
        jobs=[([replace(c) for c in cs],p,m) for cs,p,m in jobs]
        if any(Path(p).resolve() in [Path(c.path).resolve() for c in self.clips] for _,p,_ in jobs):messagebox.showerror('Export','Cannot overwrite a source file. Choose another name.');return
        self.exporting=True;self.quit_after_export=False
        self.busy=True;self.add.configure(state='disabled');self.status.set('Exporting audio…');ui.update_actions(self)
        def work():
            errors=[];done=[]
            for cs,p,m in jobs:
                p=Path(p);tmp=None
                try:
                    fd,t=tempfile.mkstemp(prefix='.musiccut-',suffix=p.suffix,dir=p.parent);os.close(fd);tmp=Path(t)
                    if m=="mp3":export_mp3(self.bin,cs,tmp)
                    else:checked(copy_command(self.bin,cs[0],tmp) if m=='copy' else exact_command(self.bin,cs,tmp,m));out=probe(self.bin,tmp)
                    if m not in ('copy','mp3') and (out.samples!=sum(c.end-c.start for c in cs) or out.rate!=cs[0].rate or out.channels!=cs[0].channels):raise RuntimeError('Sample count or audio format verification failed.')
                    os.replace(tmp,p);done.append(str(p))
                except Exception as e:errors.append(f'{p.name}: {e}')
                finally:
                    if tmp and tmp.exists():
                        try:tmp.unlink()
                        except OSError:pass
            self.after(0,lambda:self.finish_export(done,errors))
        threading.Thread(target=work,daemon=True).start()
    def finish_export(self,done,errors):
        self.exporting=False
        self.busy=False;self.add.configure(state='normal');self.status.set(f'Exported: {len(done)}');ui.update_actions(self)
        if self.quit_after_export and not errors:
            self.close()
            return
        if errors:messagebox.showwarning('Export',f'Saved: {len(done)}\n\n'+'\n'.join(errors))
        else:messagebox.showinfo('Export complete','Saved:\n'+'\n'.join(done))
    def close(self):
        if getattr(self,'exporting',False):
            self.quit_after_export=True
            self.status.set('Finishing export before closing…')
            return
        if self.busy and not messagebox.askyesno('Quit','Processing is still in progress. Quit anyway?'):return
        self.stop();self.destroy()
    def destroy(self):
        if self.proc:
            try:self.proc.terminate()
            except OSError:pass
        if self.row_scroll_job is not None:
            try:self.after_cancel(self.row_scroll_job)
            except tk.TclError:pass
        if hasattr(self,'drop'):self.drop.close()
        if hasattr(self,'_tick_job'):
            try:self.after_cancel(self._tick_job)
            except tk.TclError:pass
        super().destroy()

if __name__=='__main__':
    app=App()
    if len(sys.argv)>1:app.after(150,lambda:app.import_selected(sys.argv[1:]))
    app.mainloop()

