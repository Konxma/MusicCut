from playback import Session
from engine import *
import preferences as prefs
from preferences import tr
import ui,storage
from archive_import import scan_inputs, materialize_ordered, AUDIO_SUFFIXES
from zip_picker import ZipOrderDialog
from windows_drop import WindowsDrop
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import threading,time,tempfile,gc
from dataclasses import replace

AUDIO_GLOB=' '.join('*'+s for s in sorted(AUDIO_SUFFIXES))
def formats():return [(tr('Audio files and ZIP','Аудіофайли та ZIP'),AUDIO_GLOB+' *.zip'),(tr('ZIP archives','ZIP архіви'),'*.zip'),(tr('Audio files','Аудіофайли'),AUDIO_GLOB),(tr('All files','Усі файли'),'*.*')]

class App(tk.Tk):
    def __init__(self,persist=False):
        super().__init__();self.title(tr('MusicCut 1.10.1 — Audio editor','MusicCut 1.10.1 — Редактор аудіо'));self.geometry('1200x780');self.minsize(960,720);self.configure(bg=ui.BG)
        self.persist=persist;self.last_saved=None
        self.player=None
        self.player_paused=False
        ui.install_space(self)
        self.bin=find_tools();self.clips=[];self.sel=-1;self.busy=False;self.scale=5;self.drag=None;self.proc=None;self.queue=[];self.playing=None
        # A cursor is independent of playback. Clip object identity keeps it attached during a reorder.
        self.cursor=None;self.play_mode='all';self.scrub=None;self.trim_before=None;self.row_drag=None;self.row_scroll_job=None;self.undo_stack=[];self.redo_stack=[]
        self.link_window=None;self.sort_dialog=None;self.status=tk.StringVar(value=tr('Ready','Готово') if self.bin else tr('Set up FFmpeg','Налаштуйте FFmpeg'));self.build();self.draw();self._tick_job=self.after(70,self.tick);self.protocol('WM_DELETE_WINDOW',self.close)
        self.drop=WindowsDrop(self,self.import_selected)
    def run(self):
        # Tk resources must be finalized on the thread that created Tcl. CPython's
        # automatic cycle collector can otherwise run inside a decoder/art worker.
        automatic=gc.isenabled()
        if automatic:gc.disable()
        def collect():
            if gc.get_count()[0]>=gc.get_threshold()[0]:
                counts=gc.get_count()
                gc.collect(2 if counts[2]>=10 else 1 if counts[1]>=10 else 0)
            if not getattr(self,'closing',False):self.after(800,collect)
        try:
            if automatic:self.after(800,collect)
            self.mainloop()
        finally:
            if automatic:
                gc.collect()
                gc.enable()
    def build(self):
        ui.build(self)
    def open_player(self):
        if self.player is None:
            from player import Player
            self.player=Player(self)
        return self.player.show()
    def to_player(self,whole=False):
        if self.busy or not self.clips or not whole and self.sel<0:return
        self.open_player().add_clips(self.clips if whole else [self.clips[self.sel]])
    def player_state(self,playing):
        self.player_btn.configure(style='Current.TButton' if playing else 'Choice.TButton')
        ui.update_actions(self)
    def stop_audio(self):
        if self.player and self.player.proc:self.player.stop()
        else:self.stop()
    def appearance(self,key,value):
        if self.busy or self.drag or self.row_drag or self.sort_dialog or getattr(prefs,key)==value:return
        left=self.cv.xview()[0]
        fields=self.start.get(),self.end.get()
        reopen=bool(self.player and self.player.window)
        if reopen:self.player.hide()
        setattr(prefs,key,value)
        self.drop.close()
        for child in self.winfo_children():child.destroy()
        ui.palette()
        self.configure(bg=ui.BG)
        self.title(tr('MusicCut 1.10.1 — Audio editor','MusicCut 1.10.1 — Редактор аудіо'))
        self.status.set(tr('Ready','Готово') if self.bin else tr('Set up FFmpeg','Налаштуйте FFmpeg'))
        self.build()
        self.refresh(save=False)
        self.update_idletasks()
        self.cv.xview_moveto(left)
        self.start.set(fields[0]);self.end.set(fields[1])
        self.drop=WindowsDrop(self,self.import_selected)
        if self.player:self.player_state(bool(self.player.proc))
        if reopen:self.open_player()
        try:prefs.save()
        except OSError:self.status.set(tr('Could not save preferences','Не вдалося зберегти налаштування'))
    def configure_ffmpeg(self):
        p=filedialog.askdirectory(title=tr('Folder containing ffmpeg.exe, ffprobe.exe and ffplay.exe','Папка з ffmpeg.exe, ffprobe.exe і ffplay.exe'))
        if not p:return
        p=Path(p);p=p/'bin' if (p/'bin'/'ffmpeg.exe').exists() else p
        if not all((p/(n+'.exe')).is_file() for n in ('ffmpeg','ffprobe','ffplay')):messagebox.showerror('FFmpeg',tr('Could not find all three executables.','Не знайдено три потрібні виконувані файли.'));return
        self.bin=p
        try:(BASE/'settings.json').write_text(json.dumps({'ffmpeg_dir':str(p)},ensure_ascii=False),'utf-8')
        except OSError:pass
        self.status.set(tr('FFmpeg configured','FFmpeg налаштовано'))
    def ensure(self):
        if not self.bin:self.configure_ffmpeg()
        return self.bin is not None
    def download_history(self):
        if self.link_window or self.busy or self.sort_dialog:return
        self.import_link()
        if self.link_window:
            self.link_window.update_idletasks()
            self.link_window.history()
            self.link_window.history_dialog.direct=True
    def import_link(self):
        if self.link_window:self.link_window.lift();return
        if self.busy or self.sort_dialog or not self.ensure():return
        from link_dialog import LinkDialog
        self.stop();self.link_window=LinkDialog(self)
    def import_files(self):
        if self.busy or not self.ensure():return
        paths=filedialog.askopenfilenames(title=tr('Add audio files or ZIP','Додати аудіофайли або ZIP'),filetypes=formats())
        if paths:self.import_selected(paths)
    def import_selected(self,paths,origins=None):
        if self.link_window:self.link_window.lift();return
        if self.busy:self.status.set(tr('Wait for the current import or export to finish','Зачекайте завершення поточного імпорту або експорту'));return
        if self.sort_dialog is not None:
            self.sort_dialog.lift();return
        if not paths or not self.ensure():return
        if not any(Path(p).suffix.lower()=='.zip' for p in paths):self.import_paths([(p,None) for p in paths],origins=origins);return
        self.stop();self.status.set(tr('Checking ZIP…','Перевірка ZIP…'));self.update_idletasks()
        items,warnings=scan_inputs(paths)
        if not items:
            self.status.set(tr('No usable tracks in ZIP','У ZIP немає доступних треків'));messagebox.showwarning(tr('Import ZIP','Імпорт ZIP'),'\n\n'.join(warnings) or tr('No audio files found','Аудіофайлів не знайдено'));return
        def confirmed(ordered,notes):
            self.sort_dialog=None;self.import_paths([],archive_tracks=ordered,initial_errors=notes)
        def cancelled():
            self.sort_dialog=None;self.status.set(tr('ZIP import canceled','Імпорт ZIP скасовано'))
        self.sort_dialog=ZipOrderDialog(self,items,warnings,confirmed,cancelled);self.status.set(tr('Choose track order before importing','Виберіть порядок треків перед імпортом'))
    def timeline_rows(self):
        return [dict(path=c.path,start=c.start,end=c.end,source_url=c.source_url,history_key=c.history_key)
                for c in self.clips]
    def checkpoint(self,rows=None):
        if not self.persist:return
        if rows is None:rows=self.timeline_rows()
        if self.last_saved==rows:return
        try:storage.save_timeline(rows)
        except OSError:
            self.status.set(tr('Could not save the timeline. Save the project manually.','Не вдалося зберегти доріжку. Збережи проєкт вручну.'))
        else:self.last_saved=rows
    def checkpoint_import(self,paths,origins):
        self.checkpoint(self.timeline_rows()+[dict(path=str(p),source_url=link,history_key=key)
                                             for p,(link,key) in zip(paths,origins)])
    def restore_timeline(self):
        if self.busy or self.clips or self.link_window or self.sort_dialog or not self.bin:return
        try:rows=storage.last_timeline()
        except (OSError,ValueError,TypeError,KeyError,AttributeError):
            self.status.set(tr('Could not restore the timeline. Check History.','Не вдалося відновити доріжку. Перевір історію.'))
            return
        paths=[];origins=[];skipped=[]
        for row in rows:
            try:
                path=Path(row['path'])
                # Only local audio files, never an arbitrary URL or a network share.
                if not path.is_absolute() or path.drive.startswith('\\') or path.suffix.lower() not in AUDIO_SUFFIXES:
                    raise ValueError
                bounds=(int(row['start']),int(row['end'])) if 'end' in row else None
            except (KeyError,ValueError,TypeError,OverflowError):
                skipped.append('Invalid item');continue
            paths.append((path,bounds));origins.append((row.get('source_url',''),row.get('history_key','')))
        if paths:
            self.import_paths(paths,True,initial_errors=skipped,origins=origins,recovering=True)
        elif skipped:self.status.set(tr('Files unavailable. Check History.','Файли недоступні. Перевір історію.'))
    def import_paths(self,paths,replacing=False,archive_tracks=None,initial_errors=(),origins=None,recovering=False):
        if self.busy or not self.ensure():return
        self.stop();self.busy=True;self.add.configure(state='disabled');self.status.set(tr('Extracting audio from ZIP…','Розпакування аудіофайлів із ZIP…') if archive_tracks is not None else tr('Analyzing audio and building waveforms…','Аналіз аудіо та побудова хвиль…'));ui.update_actions(self)
        from link_engine import Control,share_url
        self.audio_ctrl=ctrl=Control()
        # A finished download must survive closing the app during waveform generation.
        if origins and paths and not recovering and not replacing:
            self.checkpoint_import([p for p,_ in paths],origins)
        def work():
            result=[];errors=list(initial_errors);jobs=list(paths)
            if archive_tracks is not None:
                extracted,notes=materialize_ordered(archive_tracks);errors.extend(notes);jobs.extend((p,None) for p in extracted)
                self.after(0,lambda:self.status.set(tr('Analyzing audio and building waveforms…','Аналіз аудіо та побудова хвиль…')))
            for idx,(p,bounds) in enumerate(jobs):
                if ctrl.stop.is_set():return
                if len(jobs)>1:self.after(0,lambda i=idx:self.status.set(tr('Analyzing ','Аналіз ')+f'{i+1}/{len(jobs)}'))
                try:
                    if recovering and not Path(p).is_file():raise FileNotFoundError(Path(p).name)
                    c=probe(self.bin,p,ctrl)
                    if bounds:c.start=max(0,min(c.samples-1,int(bounds[0])));c.end=max(c.start+1,min(c.samples,int(bounds[1])))
                    if origins and idx<len(origins):
                        url,key=origins[idx]
                        c.source_url=share_url(url)
                        if isinstance(key,str) and re.fullmatch(r'[a-f0-9]{32}:\d{1,4}',key):c.history_key=key
                    try:c.peaks=waveform(self.bin,c,ctrl)
                    except Exception:pass
                    result.append(c)
                except Exception as e:errors.append(f'{Path(p).name}: {e}')
            if ctrl.stop.is_set():return
            self.after(0,lambda:self.finish_import(result,errors,replacing,recovering))
        threading.Thread(target=work,daemon=True).start()
    def finish_import(self,r,e,replacing,recovering=False):
        self.busy=False;self.add.configure(state='normal');first=0 if replacing else len(self.clips)
        if r:self.remember()
        if replacing and r:self.clips=r
        else:self.clips.extend(r)
        if r:self.sel=min(first,len(self.clips)-1);self.cursor=(self.clips[self.sel],0.0)
        elif not self.clips:self.sel=-1;self.cursor=None
        self.refresh(save=not (recovering and e));self.fit()
        if recovering:
            self.status.set(tr(f'Restored {len(r)} tracks',f'Відновлено треків: {len(r)}')+
                            (tr(f' · Unavailable: {len(e)}. Check History.',f' · Недоступно: {len(e)}. Перевір історію.') if e else ''))
        else:
            self.status.set(tr(f'Added: {len(r)} · Total: {len(self.clips)}',f'Додано: {len(r)} · Усього: {len(self.clips)}'))
            if e:messagebox.showwarning(tr('Import','Імпорт'),'\n\n'.join(e))
    def refresh(self,save=True):
        for i in self.tree.get_children():self.tree.delete(i)
        for i,c in enumerate(self.clips):self.tree.insert('','end',iid=str(i),values=(c.name,tc(c.length,True),tr(f'{"PCM" if c.codec.startswith("pcm_") else c.codec.upper()} · {c.rate/1000:g} kHz',f'{"PCM" if c.codec.startswith("pcm_") else c.codec.upper()} · {c.rate/1000:g} кГц')))
        if self.sel>=0:self.tree.selection_set(str(self.sel));self.tree.see(str(self.sel))
        self.fields();self.draw()
        if save and not self.busy:self.checkpoint()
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
    def history_key(self,e):
        # Windows virtual keys also work with the Ukrainian keyboard layout.
        if e.state & 0x20000:return
        if e.keycode==90:return self.redo() if e.state & 1 else self.undo()
        if e.keycode==89:return self.redo()
        if e.state&1 and ui.copy_key(e) and self.sel>=0 and self.shortcut_allowed(True):
            return ui.copy_links(self,[self.clips[self.sel].source_url],self.status.set)
    def undo(self,e=None):
        if self.drag and self.trim_before:
            i,_,_,start,end,_=self.drag
            if (start,end)==(self.clips[i].start,self.clips[i].end):
                self.drag=self.trim_before=None
                return 'break'
            self.release(None)
        if self.busy or self.sort_dialog is not None or self.drag or self.row_drag or not self.undo_stack:return 'break'
        self.redo_stack.append(self.snapshot());self.restore(self.undo_stack.pop());self.status.set(tr('Undone','Дію скасовано'));ui.update_actions(self);return 'break'
    def redo(self,e=None):
        if self.busy or self.sort_dialog is not None or self.drag or self.row_drag or not self.redo_stack:return 'break'
        self.undo_stack.append(self.snapshot());self.restore(self.redo_stack.pop());self.status.set(tr('Redone','Дію повторено'));ui.update_actions(self);return 'break'
    def bounds(self):
        if self.sel<0 or self.busy:return
        c=self.clips[self.sel]
        try:
            a=trim_sample(self.start.get(),c,c.start)
            b=trim_sample(self.end.get(),c,c.end,True)
            if not 0<=a<b<=c.samples:raise ValueError(tr('Start and end must be within the track. Start must be earlier than end.','Початок і кінець мають бути в межах оригіналу, початок < кінець.'))
        except ValueError as e:messagebox.showerror(tr('Trim range','Час обрізання'),str(e));return
        if (a,b)==(c.start,c.end):self.fields();return
        self.remember();self.stop();absolute=c.start/c.rate+self.cursor[1] if self.cursor and self.cursor[0] is c else a/c.rate;c.start,c.end=a,b;self.cursor=(c,max(0.0,min(c.length,absolute-c.start/c.rate)));self.refresh();self.status.set(tr(f'Trimmed to {tc(c.length,True)}',f'Обрізано до {tc(c.length,True)}'))
    def reset(self):
        if self.sel<0 or self.busy:return
        c=self.clips[self.sel]
        if c.start==0 and c.end==c.samples:self.fields();return
        self.remember();self.stop();c.start=0;c.end=c.samples;self.cursor=(c,0.0);self.refresh();self.status.set(tr('Full track restored','Відновлено повну довжину треку'))
    def remove(self):
        if self.sel<0 or self.busy:return
        self.remember();self.stop();removed=self.clips.pop(self.sel);self.sel=min(self.sel,len(self.clips)-1)
        if self.cursor and self.cursor[0] is removed:self.cursor=(self.clips[self.sel],0.0) if self.sel>=0 else None
        self.refresh();self.status.set(tr('Removed from project. Original unchanged.','Вилучено з проєкту. Оригінал не змінено.'))
    def clear_timeline(self):
        if not self.clips or self.busy or self.drag or self.row_drag:return
        self.remember();self.stop()
        self.clips=[];self.sel=-1;self.cursor=None
        self.refresh()
        self.status.set(tr('Timeline cleared · Ctrl+Z to restore','Доріжку очищено · Ctrl+Z для відновлення'))
    def reorder(self,d):
        self.move_clip(self.sel,self.sel+d)
    def move_clip(self,a,b):
        if self.busy or not 0<=a<len(self.clips) or not 0<=b<len(self.clips) or a==b:return False
        self.remember();item=self.clips.pop(a);self.clips.insert(b,item);self.sel=b
        # Do not restart the sound: the active clip remains the same object, and its next clips follow the new order.
        if self.playing and self.play_mode=='all':
            self.proc.order=tuple(self.clips)
            active_index=self.clip_index(self.playing[0]);self.queue=self.clips[active_index+1:] if active_index>=0 else []
        self.refresh();self.status.set(tr(f'Moved to position {b+1}',f'Трек переміщено на позицію {b+1}'));return True
    def row_press(self,e):
        if self.busy:return
        row=self.tree.identify_row(e.y)
        if not row or self.tree.identify_region(e.x,e.y)!='cell':self.row_drag=None;return
        self.row_drag={'iid':row,'source':int(row),'x0':e.x,'y0':e.y,'y':e.y,'active':False}
    def player_drop(self,e):
        if e is None or not hasattr(e,'x_root') or not hasattr(e,'y_root'):return False
        try:
            w=self.winfo_containing(e.x_root,e.y_root)
            return w in (self.player_btn,self.enqueue_btn) or bool(w and self.player and
                        self.player.window and w.winfo_toplevel() is self.player.window)
        except (KeyError,tk.TclError):return False
    def row_motion(self,e):
        d=self.row_drag
        if not d:return
        d['y']=e.y
        if not d['active'] and max(abs(e.y-d['y0']),abs(e.x-d['x0']))<6:return
        if not d['active']:
            d['active']=True;self.tree.configure(cursor='fleur');self.row_scroll_job=self.after(120,self.row_autoscroll)
        d['player']=self.player_drop(e)
        if d['player']:self.status.set(tr('Release to add to player','Відпусти, щоб додати в плеєр'))
        else:self.row_target()
        return 'break'
    def row_target(self):
        d=self.row_drag
        if not d or not d['active']:return
        y=max(28,min(self.tree.winfo_height()-3,d['y']));target=self.tree.identify_row(y)
        if not target:
            visible=[i for i in self.tree.get_children() if self.tree.bbox(i)]
            if visible:target=visible[0] if y<=32 else visible[-1]
        if target and target!=d['iid']:
            new=self.tree.index(target);self.tree.move(d['iid'],'',new);self.status.set(tr(f'Moving to position {new+1}',f'Переміщення треку · позиція {new+1}'))
    def row_autoscroll(self):
        self.row_scroll_job=None;d=self.row_drag
        if not d or not d['active']:return
        if not d.get('player'):
            if d['y']<42:self.tree.yview_scroll(-1,'units');self.row_target()
            elif d['y']>self.tree.winfo_height()-20:self.tree.yview_scroll(1,'units');self.row_target()
        self.row_scroll_job=self.after(120,self.row_autoscroll)
    def row_release(self,e=None):
        d=self.row_drag;self.row_drag=None
        if self.row_scroll_job is not None:
            self.after_cancel(self.row_scroll_job);self.row_scroll_job=None
        if not d or not d['active']:return
        self.tree.configure(cursor='');target=self.tree.index(d['iid'])
        if self.player_drop(e):
            self.tree.move(d['iid'],'',d['source'])
            p=self.open_player()
            p.window.show_library(False)
            p.add_clips([self.clips[d['source']]])
            self.status.set(p.message)
            return 'break'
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
    def space_wave(self,x,y):
        if not self.shortcut_allowed(True) or self.scrub:return
        if self.proc:self.stop();return
        point=self.cv.canvasx(x)
        for i,start,end in self.segments():
            if start<=point<end:
                if self.cursor is None or self.cursor[0] is not self.clips[i] or y<44:
                    self.seek_canvas(point)
                self.resume_cursor('all')
                return
        self.space(None)
    def press(self,e):
        if self.busy or not self.clips:return
        self.cv.focus_set()
        x=self.cv.canvasx(e.x);segments=self.segments()
        # A selected clip's trim handles take priority at adjacent clip seams.
        for i,a,b in segments:
            if e.y>=44 and i==self.sel and min(abs(x-a),abs(x-b))<=8:
                self.trim_before=self.snapshot();self.stop();c=self.clips[i];edge='start' if abs(x-a)<=abs(x-b) else 'end';self.drag=(i,edge,x,c.start,c.end,c.rate/self.scale);return 'break'
        # On either the ruler or waveform, click/drag the playhead. Resume only after release.
        self.scrub_origin=(next((self.clips[i] for i,a,b in segments if e.y>=44 and a<=x<b),None),
                           self.position(),self.sel)
        self.scrub=(self.proc is not None,self.play_mode);self.stop();self.seek_canvas(x);return 'break'
    def move(self,e):
        if self.scrub:
            if self.scrub_origin[0] and self.player_drop(e):
                self.status.set(tr('Release to add to player','Відпусти, щоб додати в плеєр'))
            else:self.seek_canvas(self.cv.canvasx(e.x))
            return 'break'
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
            clip,previous,selected=self.scrub_origin
            self.scrub_origin=None
            if clip and self.player_drop(e):
                self.cursor=previous
                self.select(selected)
                self.playhead()
                p=self.open_player()
                p.add_clips([clip])
                self.status.set(p.message)
            if resume and self.cursor:self.resume_cursor(mode,restart_finished=False)
            return 'break'
    def space(self,e):
        if not self.shortcut_allowed(True):return
        if self.player and self.player.proc:
            self.player.pause();self.player_paused=True
        elif self.player_paused and self.player.current:self.player.toggle()
        elif self.proc:self.stop()
        elif self.cursor:self.resume_cursor('all')
        elif self.sel>=0:self.play_selected()
        return 'break'
    def shortcut_allowed(self,exclude_entries=False):
        focus=self.focus_get()
        return not self.busy and self.sort_dialog is None and not self.row_drag and not self.drag and (focus is None or focus.winfo_toplevel() is self) and (not exclude_entries or focus not in (self.e1,self.e2))
    def position(self):
        if self.playing:
            if self.proc:return self.proc.position
            c,started,offset=self.playing
            if self.clip_index(c)>=0:return c,max(0.0,min(c.length,offset+time.monotonic()-started))
        if self.cursor and self.clip_index(self.cursor[0])>=0:return self.cursor[0],max(0.0,min(self.cursor[0].length,self.cursor[1]))
        return None
    def set_cursor(self,clip,offset):
        i=self.clip_index(clip)
        if i<0:return
        self.player_paused=False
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
        if self.sel<0:return
        pos=self.position()
        offset=pos[1] if pos and pos[0] is self.clips[self.sel] else 0.0
        self.start_play(list(range(self.sel,len(self.clips))),offset=offset,mode='all')
    def preview_single(self,e=None):
        if not self.shortcut_allowed(True):return
        if self.proc:self.stop()
        elif self.sel>=0:self.start_play([self.sel],mode='single')
        return 'break'
    def resume_cursor(self,mode,restart_finished=True):
        pos=self.position()
        if not pos:return
        c,offset=pos;i=self.clip_index(c)
        if i<0:return
        if not restart_finished and offset>=c.length and (mode!='all' or i==len(self.clips)-1):self.status.set(tr('End of track','Кінець треку'));self.playhead();return
        self.start_play(list(range(i,len(self.clips))) if mode=='all' else [i],offset=offset,mode=mode)
    def start_play(self,ids,offset=None,mode=None):
        if self.busy or not ids or not self.ensure():return
        self.player_paused=False
        if self.player:self.player.pause()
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
        try:
            self.proc=Session(self.bin,clips,max(0,float(offset)),fade_ms=prefs.fade_ms)
            self.queue=clips[1:]
            self.show_playing(clips[0],offset)
        except OSError as e:self.stop();messagebox.showerror(tr('Playback','Відтворення'),str(e))
    def show_playing(self,c,offset):
        follow=self.playing and self.clip_index(self.playing[0])==self.sel
        self.cursor=(c,offset)
        self.playing=(c,time.monotonic(),offset)
        self.status.set(tr('Playing: ','Відтворення: ')+c.name)
        if follow:self.select(self.clip_index(c))
        self.playhead()
        ui.update_actions(self)
    def playhead(self):
        self.cv.delete('playhead')
        pos=self.position()
        if pos:
            c,offset=pos;i=self.clip_index(c)
            for j,a,b in self.segments():
                if j==i:
                    x=a+min(1,offset/max(.000001,c.length))*(b-a);self.cv.create_line(x,0,x,self.cv.winfo_height(),fill=('#AD3F24' if prefs.theme=='light' else '#F0F8F7'),width=2,tags='playhead');self.cv.create_polygon(x-5,0,x+5,0,x,10,fill=('#AD3F24' if prefs.theme=='light' else '#F0F8F7'),outline='',tags='playhead');break
            self.position_label.configure(text=tr(f'Position {tc(self.total_position(pos),True)}  ·  Track {tc(offset,True)}',f'Позиція {tc(self.total_position(pos),True)}  ·  Трек {tc(offset,True)}'))
        else:self.position_label.configure(text=tr('Position 00:00.000','Позиція 00:00.000'))
    def tick(self):
        try:
            self.drop.poll()
            if self.player and self.player.window:self.player.window.poll()
            self.tick_audio()
        finally:
            if not getattr(self,'closing',False):self._tick_job=self.after(40,self.tick)
    def tick_audio(self):
        if self.player:self.player.tick()
        if self.proc:
            c,offset=self.proc.position
            if self.playing[0] is not c:
                self.queue=self.clips[self.clip_index(c)+1:] if self.play_mode=='all' else []
                self.show_playing(c,offset)
            if self.proc.returncode is not None:
                error=self.proc.error
                self.cursor=self.proc.position
                self.proc=self.playing=None
                self.queue=[]
                self.status.set(tr('Playback failed: ','Помилка відтворення: ')+error if error else tr('Playback finished','Відтворення завершено'))
                self.draw()
            else:self.playhead()
    def stop(self):
        was_playing=self.proc is not None or bool(self.queue)
        pos=self.position()
        if pos:self.cursor=pos
        self.queue=[];self.playing=None
        if self.proc:
            try:
                self.proc.terminate()
            except OSError:pass
            self.proc=None
        self.playhead();ui.update_actions(self)
        if was_playing:self.status.set(tr('Stopped','Зупинено'))
    def save_project(self):
        if not self.clips:return
        p=filedialog.asksaveasfilename(initialdir=storage.initial(self,'Projects'),defaultextension='.musiccut',filetypes=[('MusicCut','*.musiccut')],title=tr('Save project','Зберегти проєкт'))
        if p:
            try:Path(p).write_text(json.dumps({'version':1,'clips':self.timeline_rows()},ensure_ascii=False,indent=2),'utf-8');self.status.set(tr('Project saved','Проєкт збережено'))
            except OSError as e:messagebox.showerror(tr('Project','Проєкт'),str(e))
    def open_project(self):
        if self.busy:return
        p=filedialog.askopenfilename(initialdir=storage.initial(self,'Projects'),filetypes=[('MusicCut','*.musiccut')],title=tr('Open project','Відкрити проєкт'))
        if p:
            try:
                d=json.loads(Path(p).read_text('utf-8'));paths=[(x['path'],(x['start'],x['end'])) for x in d['clips']]
                if not paths:raise ValueError(tr('Empty project','Проєкт порожній'))
                origins=[(row.get('source_url',''),row.get('history_key','')) for row in d['clips']]
                self.import_paths(paths,True,origins=origins)
            except (OSError,ValueError,KeyError,TypeError) as e:messagebox.showerror(tr('Project','Проєкт'),str(e))
    def export_dialog(self,selected):
        if self.busy or not self.ensure():return
        cs=[self.clips[self.sel]] if selected and self.sel>=0 else list(self.clips) if not selected else []
        if not cs:messagebox.showinfo(tr('Export','Експорт'),tr('Add and select a track.','Додайте та виберіть трек.'));return
        self.stop();win=tk.Toplevel(self);ui.dark_title(win);win.title(tr('Export audio','Експорт аудіо'));win.configure(bg=ui.SURFACE);win.transient(self);win.resizable(False,False)
        def dismiss():
            if not win.winfo_exists():return
            win.grab_release()
            win.destroy()
            self.lift()
            self.focus_set()
        win.protocol('WM_DELETE_WINDOW',dismiss)
        f=ttk.Frame(win,padding=24);f.pack(fill='both',expand=True);ttk.Label(f,text=tr('Export format','Формат експорту'),font=('Segoe UI Semibold',16)).pack(anchor='w');ttk.Label(f,text=tr(f'Tracks: {len(cs)}  ·  {tc(sum(c.length for c in cs),True)}',f'Треків: {len(cs)}  ·  {tc(sum(c.length for c in cs),True)}'),style='Meta.TLabel').pack(anchor='w',pady=(4,16));mode=tk.StringVar(value='mp3' if mp3_ok(cs) else 'wav' if compatible(cs) else '')
        for val,title,desc,ok in [('mp3',tr('MP3 — stream copy','MP3 — без перекодування'),tr('Copies original frames. Cuts are approximate and gaps may occur.','Копіює аудіокадри. Межі приблизні, на стиках можливі паузи.') if mp3_ok(cs) else tr('Requires MP3 tracks with matching sample rates and channel counts.','Потрібні лише MP3 з однаковою частотою та кількістю каналів.'),mp3_ok(cs)),('wav',tr('WAV — sample-accurate cuts','WAV — точне обрізання'),tr(f'No additional compression · {pcm_codec(cs).replace("pcm_","").upper()} · original sample rate.',f'Рекомендовано. Без нового стиснення · {pcm_codec(cs).replace("pcm_","").upper()} · початкова частота.'),compatible(cs)),('flac',tr('FLAC — lossless compression','FLAC — стиснення без втрат'),tr('For integer sources up to 24 bits.','Для сумісних цілочисельних джерел до 24 біт.'),flac_ok(cs)),('copy',tr('Original format — stream copy','Оригінальний формат — без перекодування'),tr('Cuts follow audio packet boundaries.','Межі обрізання приблизні (аудіопакети).'),len(cs)==1)]:
            opt=ttk.Frame(f,padding=(0,8));opt.pack(fill='x');rb=ttk.Radiobutton(opt,text=title,variable=mode,value=val);rb.pack(anchor='w');rb.configure(state='normal' if ok else 'disabled');ttk.Label(opt,text=desc,style='Meta.TLabel',wraplength=440).pack(anchor='w',padx=(27,0),pady=(2,0))
        if not compatible(cs):ttk.Label(f,text=tr('Sample rates or channels differ. Export separate WAV files to avoid resampling.','Різні частоти або канали: експортуйте окремі WAV без ресемплінгу.'),foreground=('#F8B974' if prefs.theme=='dark' else '#965F35'),wraplength=440).pack(anchor='w',pady=8)
        def choose():
            m=mode.get()
            if not compatible(cs) and m!='copy':messagebox.showerror(tr('Incompatible settings','Несумісні параметри'),tr('Choose Separate WAVs.','Використайте «Окремі WAV».'),parent=win);return
            ext=Path(cs[0].path).suffix if m=='copy' else '.'+m;stem=Path(cs[0].name).stem+'_cut' if len(cs)==1 else 'MusicCut_mix';p=filedialog.asksaveasfilename(parent=win,initialdir=storage.initial(win,'Exports'),initialfile=stem+ext,defaultextension=ext,filetypes=[(tr('Audio file','Аудіофайл'),'*'+ext)])
            if not p:
                dismiss();return
            if p and Path(p).suffix.lower()!=ext.lower():
                messagebox.showwarning(tr('Export format','Формат експорту'),tr(f'This format requires the extension {ext}. Choose the format in the export window.',f'Для вибраного формату потрібне розширення {ext}. Виберіть формат у вікні експорту.'),parent=win)
                return
            if p:dismiss();self.export_jobs([(cs,p,m)])
        def separate():
            folder=filedialog.askdirectory(parent=win,initialdir=storage.initial(win,'Exports'),title=tr('Folder for separate WAV files','Папка для окремих WAV'))
            if not folder:return
            jobs=[];used=set()
            for c in cs:
                stem=Path(c.name).stem+'_cut';p=Path(folder)/(stem+'.wav');n=2
                while p.exists() or str(p).lower() in used:p=Path(folder)/(f'{stem}_{n}.wav');n+=1
                used.add(str(p).lower());jobs.append(([c],str(p),'wav'))
            dismiss();self.export_jobs(jobs)
        ui.line(f);row=ttk.Frame(f);row.pack(fill='x',pady=(16,0));export=ttk.Button(row,text=tr('Export','Експорт'),style='Primary.TButton',command=choose);export.pack(side='right');export.configure(state='normal' if compatible(cs) else 'disabled');ttk.Button(row,text=tr('Cancel','Скасувати'),command=dismiss).pack(side='right',padx=8)
        if len(cs)>1:ttk.Button(row,text=tr('Separate WAVs','Окремі WAV'),style='TButton' if compatible(cs) else 'Primary.TButton',command=separate).pack(side='left')
        win.bind('<Escape>',lambda e:dismiss());win.update_idletasks();win.geometry(f'+{self.winfo_rootx()+(self.winfo_width()-win.winfo_reqwidth())//2}+{self.winfo_rooty()+(self.winfo_height()-win.winfo_reqheight())//2}')
        if not win.winfo_viewable():win.wait_visibility()
        if not win.winfo_exists():return
        win.grab_set()
        win.lift()
        win.focus_set()
    def export_jobs(self,jobs):
        jobs=[([replace(c) for c in cs],p,m) for cs,p,m in jobs]
        if any(Path(p).resolve() in [Path(c.path).resolve() for c in self.clips] for _,p,_ in jobs):messagebox.showerror(tr('Export','Експорт'),tr('Cannot overwrite a source file. Choose another name.','Не можна перезаписувати оригінал. Виберіть іншу назву.'));return
        self.exporting=True;self.quit_after_export=False
        self.busy=True;self.add.configure(state='disabled');self.status.set(tr('Exporting audio…','Експорт аудіо…'));ui.update_actions(self)
        def work():
            errors=[];done=[]
            for cs,p,m in jobs:
                p=Path(p);tmp=None
                try:
                    fd,t=tempfile.mkstemp(prefix='.musiccut-',suffix=p.suffix,dir=p.parent);os.close(fd);tmp=Path(t)
                    if m=="mp3":export_mp3(self.bin,cs,tmp)
                    else:checked(copy_command(self.bin,cs[0],tmp) if m=='copy' else exact_command(self.bin,cs,tmp,m));out=probe(self.bin,tmp)
                    if m not in ('copy','mp3') and (out.samples!=sum(c.end-c.start for c in cs) or out.rate!=cs[0].rate or out.channels!=cs[0].channels):raise RuntimeError(tr('Sample count or audio format verification failed.','Перевірка кількості семплів або параметрів не пройшла.'))
                    if m=='copy' and p.suffix.lower()=='.mp3':restore_mp3_art(cs,tmp)
                    from player_art import preserve_cover
                    preserve_cover(cs,tmp)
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
        self.busy=False;self.add.configure(state='normal');self.status.set(tr(f'Exported: {len(done)}',f'Експортовано: {len(done)}'));ui.update_actions(self)
        if self.quit_after_export and not errors:
            self.close()
            return
        if errors:messagebox.showwarning(tr('Export','Експорт'),tr(f'Saved: {len(done)}\n\n',f'Збережено: {len(done)}\n\n')+'\n'.join(errors))
        else:messagebox.showinfo(tr('Export complete','Експорт завершено'),tr('Saved:\n','Збережено:\n')+'\n'.join(done))
    def close(self):
        if self.player and self.player.file_job:
            self.status.set(tr('Finishing the file operation…','Завершую роботу з файлом…'))
            if not getattr(self,'close_job',None):self.close_job=self.after(100,self.close_when_ready)
            return
        if self.link_window:
            self.quit_after_links=True;self.link_window.close();return
        if getattr(self,'exporting',False):
            self.quit_after_export=True
            self.status.set(tr('Finishing export before closing…','Завершую експорт перед закриттям…'))
            return
        if self.busy and not messagebox.askyesno(tr('Quit','Завершити'),tr('Processing is still in progress. Quit anyway?','Триває обробка. Закрити програму?')):return
        self.stop();self.destroy()
    def close_when_ready(self):
        self.close_job=None
        self.close()
    def destroy(self):
        if getattr(self,'closing',False):return
        if getattr(self,"link_window",None):
            self.quit_after_links=True;self.link_window.close();return
        self.closing=True
        if getattr(self,'close_job',None):self.after_cancel(self.close_job)
        if hasattr(self,"audio_ctrl"):self.audio_ctrl.cancel()
        if self.player:self.player.close()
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
        # Widget.master and bound commands keep cycles back to this interpreter.
        # Release them while the owner is still running, including test/reopen
        # cases where a later background worker would otherwise finalize Tk.
        self.options.clear()
        self.transport_icons.clear()
        self.player=None
        for name,value in list(vars(self).items()):
            if isinstance(value,(tk.Misc,tk.Variable,tk.Image,ui.tkfont.Font)):
                setattr(self,name,None)
        gc.collect()

if __name__=='__main__':
    # Keep the extracted runtime in use until this editor process exits.
    marker=BASE.parent/'.complete'
    runtime_lock=marker.open('rb') if marker.is_file() else None
    app=App(persist=True)
    if len(sys.argv)>1:app.after(150,lambda:app.import_selected(sys.argv[1:]))
    else:app.after_idle(app.restore_timeline)
    app.run()

