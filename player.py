"""Independent, local listening queue. No edits or downloads are required to play it."""
from collections import deque
from dataclasses import replace
from pathlib import Path
import json
import math
import os
import queue
import random
import threading
import time

from archive_import import AUDIO_SUFFIXES, ImportTrack, materialize_ordered,scan_inputs
from engine import Clip, probe
from playback import Session
import preferences as prefs
from preferences import tr


def title(c):
    return c.title or Path(c.path).stem


def unpack_clip(row):
    """Only restore local audio paths and validated sample boundaries."""
    from link_engine import share_url
    path=Path(row['path'])
    if (not path.is_absolute() or path.drive.startswith('\\') or '\0' in str(path)
            or path.suffix.lower() not in AUDIO_SUFFIXES):
        raise ValueError
    rate,samples,start,end=(int(row[k]) for k in ('rate','samples','start','end'))
    if not (1<=rate<=10000000 and 0<=start<end<=samples<2**56):
        raise ValueError
    def tag(key):
        v=row.get(key)
        return v[:1024] if isinstance(v,str) else ''
    return Clip(str(path),samples,rate,2,'stereo',tag('codec'),'',0,start,end,
                title=tag('title'),artist=tag('artist'),album=tag('album'),
                source_url=share_url(row.get('source_url')))


def track_key(c):
    return (os.path.normcase(c.path),c.start,None if c.end==c.samples else c.end,c.rate)


class Player:
    def __init__(self,app):
        self.app=app
        self.window=None
        self.tracks=[]
        self.current=None
        self.offset=0.0
        self.proc=None
        self.volume=80
        self.unmuted=80
        self.repeat='off'
        self.events=queue.SimpleQueue()
        self.pending=deque()
        self.loading=None
        self.errors=set()
        self.message=''
        self.save_at=None
        self.checkpoint_at=time.monotonic()+12
        self.file_job=None
        self.path=prefs.path.parent/'playlist.json'
        if app.persist:self.restore()

    def restore(self):
        try:
            d=json.loads(self.path.read_text('utf8'))
            if not isinstance(d,dict) or d.get('version')!=1 or not isinstance(d.get('tracks'),list):return
            self.volume=max(0,min(100,int(d.get('volume',80))))
            self.unmuted=self.volume or 80
            if d.get('repeat') in ('off','all','one'):self.repeat=d['repeat']
            for i,row in enumerate(d['tracks']):
                try:c=unpack_clip(row)
                except (ValueError,KeyError,TypeError,OverflowError):continue
                self.tracks.append(c)
                if i==d.get('index'):
                    self.current=c
                    offset=d.get('offset')
                    if isinstance(offset,(float,int)) and math.isfinite(offset):
                        self.offset=min(c.length,max(0,offset))
            if self.tracks and not self.current:self.current=self.tracks[0]
        except FileNotFoundError:pass
        except (OSError,ValueError,TypeError,OverflowError):
            self.message=tr('Could not restore the queue','Не вдалося відновити чергу')

    def save(self):
        self.save_at=None
        if not self.app.persist:return
        fields=('path','rate','samples','start','end','codec','title','artist','album','source_url')
        rows=[{key:getattr(c,key) for key in fields} for c in self.tracks]
        tmp=self.path.with_suffix(f'.{os.getpid()}.tmp')
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp.write_text(json.dumps(dict(version=1,tracks=rows,index=self.index(),
                offset=self.offset,volume=self.volume,repeat=self.repeat),ensure_ascii=False),'utf8')
            tmp.replace(self.path)
        except OSError:
            self.note(tr('Could not save the queue','Не вдалося зберегти чергу'))
            try:tmp.unlink(missing_ok=True)
            except OSError:pass

    def changed(self,rows=False):
        self.save_at=time.monotonic()+.4
        if self.window:
            if rows:self.window.render()
            self.window.refresh()

    def note(self,text):
        self.message=text
        if self.window:self.window.note.configure(text=text)

    def show(self):
        if self.window is None:
            from player_view import PlayerWindow
            self.window=PlayerWindow(self)
        self.window.deiconify()
        self.window.lift()
        self.window.focus_set()
        return self

    def hide(self):
        if self.window:
            old=self.window
            self.window=None
            old.destroy()

    def index(self,track=None):
        target=track or self.current
        return next((i for i,c in enumerate(self.tracks) if c is target),-1)

    def add_clips(self,clips):
        # Snapshot trim points now, even if another batch is being analyzed.
        if self.window:self.window.show_library(False)
        copies=[replace(c,peaks=[]) for c in clips]
        if self.loading:self.pending.append((copies,None))
        else:self.append(copies)

    def append(self,clips,skipped=0,play=False):
        known={track_key(c):c for c in self.tracks}
        count=0
        for c in clips:
            key=track_key(c)
            if key not in known:
                self.tracks.append(c)
                known[key]=c
                count+=1
            elif c.source_url and not known[key].source_url:
                known[key].source_url=c.source_url
        if clips and not self.proc and (not self.current or not self.offset):
            first=known[track_key(clips[0])]
            if first is not self.current:self.current,self.offset=first,0
        if self.proc:self.proc.order=tuple(self.tracks)
        msg=tr(f'Added {count} to the queue',f'Додано до черги: {count}')
        if not count and clips:msg=tr('Already in the queue','Уже в черзі')
        if skipped:msg+=tr(f'  ·  Unavailable: {skipped}',f'  ·  Недоступно: {skipped}')
        self.note(msg)
        self.changed(True)
        if play and clips:self.play(self.index(known[track_key(clips[0])]))

    def add_files(self,items,metadata=None,play=False):
        """One ordered batch may mix disk files and songs in multiple archives."""
        if not items or not self.app.ensure():return
        if self.window:self.window.show_library(False)
        from link_engine import Control,share_url
        items=list(items)
        metadata=metadata if metadata is not None else [{} for _ in items]
        if self.loading:
            self.pending.append((items,metadata,play))
            return
        folder=self.app.bin
        self.loading=ctrl=Control()
        events=self.events
        self.note(tr('Reading audio…','Читаю аудіо…'))
        def read():
            result=[];skipped=0
            try:
                rows=[];groups={}
                for item,info in zip(items,metadata):
                    if ctrl.stop.is_set():return
                    if not isinstance(item,ImportTrack) and Path(item).suffix.lower()=='.zip':
                        entries,_=scan_inputs([item])
                        if not entries:skipped+=1
                    else:entries=[item]
                    for entry in entries:
                        rows.append((entry,info))
                        if isinstance(entry,ImportTrack):groups.setdefault(entry.path,[]).append(entry)
                resolved={}
                for entries in groups.values():
                    if ctrl.stop.is_set():return
                    try:paths,_=materialize_ordered(entries)
                    except (OSError,ValueError,RuntimeError):continue
                    if len(paths)==len(entries):resolved.update(zip(entries,paths))
                for i,(item,info) in enumerate(rows,1):
                    if ctrl.stop.is_set():return
                    events.put(('progress',i,len(rows)))
                    try:
                        path=Path(resolved[item] if isinstance(item,ImportTrack) else item)
                        if path.suffix.lower() not in AUDIO_SUFFIXES or not path.is_file():continue
                        c=probe(folder,path,ctrl,quick=True)
                        c.source_url=share_url(info.get('url'))
                        for field in ('title','artist','album'):
                            if info.get(field):setattr(c,field,str(info[field]))
                        result.append(c)
                    except (OSError,RuntimeError,ValueError,KeyError,TypeError):continue
            except Exception:
                # A cancelled probe or broken archive must release the next batch.
                if ctrl.stop.is_set():return
            finally:
                if not ctrl.stop.is_set():events.put(('batch',result,(max(0,len(rows)-len(result))+skipped,play)))
        threading.Thread(target=read,daemon=True,name='musiccut-playlist').start()

    def file_action(self,kind,work,caption):
        """Keep the worker independent of the lifetime of its view."""
        from link_engine import Control
        if self.file_job:return
        self.file_job=ctrl=Control()
        self.note(caption)
        self.changed()
        events=self.events
        def run():
            try:result=work(ctrl)
            except Exception as exc:events.put(('file_error',kind,str(exc)))
            else:events.put(('file_done',kind,result))
        threading.Thread(target=run,daemon=False,name='musiccut-'+kind).start()

    def change_cover(self,c,source):
        from player_art import change
        def work(ctrl):
            change(c.path,source,ctrl)
            return c.path
        self.file_action('art',work,tr('Updating cover…','Змінюю обкладинку…'))

    def save_with_cover(self,c,dest,picture=False):
        from player_art import save_copy
        folder=self.app.bin
        self.file_action('save',lambda ctrl:save_copy(folder,c,dest,ctrl,picture=picture),
                         tr('Saving a copy…','Зберігаю копію…'))

    def trash_downloads(self,paths):
        from player_library import recycle
        paths=list(dict.fromkeys(map(Path,paths)))
        if not paths or self.file_job or self.loading:return
        if self.app.busy or any(Path(c.path) in paths for c in self.app.clips):
            self.note(tr('Finish editing and remove the track from the timeline first.',
                         'Спочатку заверши редагування та вилучи цей трек із доріжки.'))
            return
        if self.proc and any(Path(c.path) in paths for c in self.tracks):self.pause()
        def work(ctrl):
            moved=[];errors=[]
            for path in paths:
                if ctrl.stop.is_set():break
                try:recycle(path)
                except Exception as exc:errors.append(f'{path.name} · {exc}')
                else:moved.append(path)
            return moved,errors
        self.file_action('trash',work,tr('Moving to Recycle Bin…','Переміщую до Кошика…'))

    def file_finished(self,kind,result,failed=False):
        self.file_job=None
        if failed:
            self.note(tr('Could not complete: ','Не вдалося виконати: ')+result[:170])
        elif kind=='art':
            if self.window and self.current and self.current.path==result:self.window.cover()
            self.note(tr('Cover updated. Save a copy to embed it.', 'Обкладинку змінено. Збережи копію, щоб вбудувати її у файл.'))
        elif kind=='save':
            self.note(tr('Saved: ','Збережено: ')+result.name)
        elif kind=='trash':
            moved,errors=result
            self.remove([i for i,c in enumerate(self.tracks) if Path(c.path) in moved])
            self.note(tr('Moved to Recycle Bin: ','У Кошику: ')+str(len(moved))+
                      (('  ·  '+errors[0]) if errors else ''))
        if self.window:
            if self.window.in_library and kind in ('save','trash'):self.window.scan_library()
            self.window.refresh()
            if failed or (kind=='trash' and result[1]):self.window.note.configure(text=self.message)

    def set_volume(self,value):
        self.volume=min(100,max(0,round(value)))
        if self.volume:self.unmuted=self.volume
        if self.proc:self.proc.volume=self.volume/100
        self.changed()

    def mute(self):
        self.set_volume(0 if self.volume else self.unmuted)

    def cycle_repeat(self):
        self.repeat={'off':'all','all':'one','one':'off'}[self.repeat]
        if self.proc:self.proc.repeat=self.repeat
        self.changed()

    def pause(self):
        if self.proc:
            c,offset=self.proc.position
            self.proc.terminate()
            self.proc=None
            if self.index(c)>=0:self.current,self.offset=c,min(c.length,offset)
            self.app.player_state(False)
            self.changed()

    def stop(self):
        self.pause()
        self.offset=0
        self.changed()

    def toggle(self):
        if self.proc:self.pause()
        elif self.current:
            if self.offset>=self.current.length:
                self.play(0 if self.index()==len(self.tracks)-1 and self.repeat!='one' else self.index())
                return
            self.play()

    def play(self,index=None,offset=None,*,retry=False):
        if not self.tracks or not self.app.ensure():return
        self.app.player_paused=False
        self.pause()
        if index is not None:self.current=self.tracks[index]
        if offset is not None:self.offset=offset
        elif index is not None:self.offset=0
        if not retry:
            self.errors.clear()
            self.note('')
        if self.app.proc:self.app.stop()
        if self.offset>=self.current.length:self.offset=0
        try:
            self.proc=Session(self.app.bin,self.tracks,self.offset,index=self.index(),
                volume=self.volume/100,repeat=self.repeat,fade_ms=prefs.fade_ms)
            self.app.player_state(True)
        except OSError as e:self.note(str(e))
        self.changed()

    def seek(self,seconds):
        if not self.current:return
        offset=min(self.current.length,max(0,seconds))
        if self.proc:
            if offset<self.current.length:self.play(self.index(),offset)
            else:self.next_track()
        else:
            self.offset=offset
            self.changed()

    def next_track(self,step=1):
        if not self.tracks:return
        self.play((self.index()+step)%len(self.tracks))

    def move(self,index,delta):
        target=index+delta
        if not (0<=index<len(self.tracks) and 0<=target<len(self.tracks)):return
        self.tracks.insert(target,self.tracks.pop(index))
        if self.proc:self.proc.order=tuple(self.tracks)
        self.changed(True)

    def shuffle(self):
        if len(self.tracks)<2:return
        old=list(self.tracks)
        random.shuffle(self.tracks)
        if self.proc:
            self.tracks.insert(0,self.tracks.pop(self.index()))
            self.proc.order=tuple(self.tracks)
        else:
            if all(x is y for x,y in zip(old,self.tracks)):self.tracks.reverse()
            self.current,self.offset=self.tracks[0],0
        self.note(tr('Queue shuffled','Чергу перемішано'))
        self.changed(True)

    def remove(self,indices):
        indices=set(indices)
        if not indices:return
        index=self.index()
        playing=bool(self.proc)
        if index in indices:self.pause()
        self.tracks=[c for i,c in enumerate(self.tracks) if i not in indices]
        if index in indices:
            new=min(index-sum(i<index for i in indices),len(self.tracks)-1)
            self.current=self.tracks[new] if self.tracks else None
            self.offset=0
        if self.proc:self.proc.order=tuple(self.tracks)
        self.note(tr('Removed from queue','Вилучено з черги'))
        self.changed(True)
        if playing and index in indices and self.tracks:self.play()

    def tick(self):
        while not self.events.empty():
            kind,a,b=self.events.get_nowait()
            if kind=='batch':
                self.loading=None
                self.append(a,*b)
                while self.pending and not self.loading:
                    items,meta,*opts=self.pending.popleft()
                    if meta is None:self.append(items)
                    else:self.add_files(items,meta,*opts)
            elif kind=='progress':self.note(tr('Reading audio','Читаю аудіо')+f'  {a} / {b}')
            elif kind=='cover' and self.window:self.window.cover_ready(a,b)
            elif kind=='library' and self.window:self.window.library_ready(a,b)
            elif kind in ('file_done','file_error'):self.file_finished(a,b,kind=='file_error')
        proc=self.proc
        if proc:
            c,offset=proc.position
            if self.index(c)>=0:
                if self.current is not c:
                    self.errors.clear()
                    self.save_at=time.monotonic()+.4
                self.current,self.offset=c,min(c.length,offset)
            if proc.returncode is not None:
                self.proc=None
                self.app.player_state(False)
                if proc.error:
                    failed=proc.failed_clip or self.current
                    self.note(tr('Cannot play ','Не вдалося відтворити ')+title(failed))
                    self.errors.add(id(failed))
                    start=self.index(failed)+1
                    if proc.failed_clip and self.repeat!='one':
                        for i in range(start,len(self.tracks)):
                            if id(self.tracks[i]) not in self.errors:
                                self.play(i,retry=True)
                                break
                elif self.index()+1<len(self.tracks):
                    # A track may have been appended while the final buffer drained.
                    self.play(self.index()+1)
                elif self.repeat!='off':
                    self.play(0 if self.repeat=='all' else self.index())
                else:self.note(tr('Queue finished','Черга завершилася'))
                self.changed()
            elif self.window:self.window.refresh()
        now=time.monotonic()
        if (self.save_at and now>=self.save_at) or (self.proc and now>=self.checkpoint_at):
            self.save()
            self.checkpoint_at=now+12

    def close(self):
        if self.loading:self.loading.cancel()
        if self.file_job:self.file_job.cancel()
        self.pending.clear()
        self.pause()
        self.save()
        self.hide()
