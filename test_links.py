import tempfile, unittest, threading, time, zipfile, json
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from PIL import Image
from engine import find_tools
from musiccut import App
import link_engine as n
import preferences,ui

class LinkTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        path_patch=patch.object(preferences,'path',self.root/'prefs.json')
        path_patch.start();self.addCleanup(path_patch.stop)
        root_patch=patch.object(n,'ROOT',self.root)
        root_patch.start();self.addCleanup(root_patch.stop)
        self.bin=find_tools()
        self.c=n.Control()
        self.src=self.root/'source.webm'
        self.c.run([self.bin/'ffmpeg.exe','-v','error','-f','lavfi','-i','sine=duration=0.8','-c:a','libopus',self.src])

    def test_spotify_versions(self):
        t=n.Track('Frustrated - Version 2','Decalius',276.58,spotify=True)
        topic=dict(id='aaaaaaaaaaa',title='Frustrated (Version 2)',channel='Decalius - Topic',duration=277)
        other=dict(topic,id='bbbbbbbbbbb',channel='Upload',title='Decalius - Frustrated V2',duration=276.58)
        for title in ['Frustrated','Frustrated Version 1','Frustrated V2 (Cover)','Frustrated V2 instrumental','Frustrated V2 live']:
            self.assertIsNone(n.score_match(t,dict(topic,title=title)))
        for field in [dict(has_drm=True),dict(availability='private'),dict(duration=320),dict(channel='Another Artist')]:
            self.assertIsNone(n.score_match(t,dict(topic,**field)))
        with patch.object(self.c,'yt',side_effect=[json.dumps(dict(entries=[])),json.dumps(dict(entries=[other,topic]))]) as yt:
            self.assertEqual(n.match(t,self.bin,self.c),n.YT+topic['id'])
            self.assertEqual(yt.call_count,2)
        demo=n.Track('Unfair... - Demo Version','Decalius',235.68,spotify=True)
        self.assertIsNotNone(n.score_match(demo,dict(topic,title='Unfair... (Demo Version)',duration=236)))
        self.assertIsNone(n.score_match(demo,dict(topic,title='Unfair...',duration=236)))

    def test_alternate_audio(self):
        t=n.Track('Intro','Band',1,spotify=True)
        ids=['aaaaaaaaaaa','bbbbbbbbbbb']
        def get_audio(bin_dir,url,dest,ctrl,emit):
            if url.endswith(ids[0]):
                (dest/'source.webm.part').write_bytes(b'incomplete')
                raise RuntimeError('Unavailable video')
            self.assertFalse((dest/'source.webm.part').exists())
            (dest/'source.webm').write_bytes(self.src.read_bytes())
            return dict(id=ids[1],title='Intro',channel='Band - Topic',duration=1)
        with patch.object(n,'candidates',return_value=iter(n.YT+i for i in ids)),patch.object(n,'fetch_audio',side_effect=get_audio):
            result=n.download(self.bin,t,1,'Original',self.root/'queue',self.c,lambda *a:None)
            self.assertTrue(result.is_file())
            self.assertEqual(result.parent.name,ids[1])
        self.assertEqual(n.single_source('https://youtu.be/aaaaaaaaaaa'),n.YT+ids[0])
        with self.assertRaises(ValueError):n.single_source('https://youtube.com/playlist?list=abcdefgh')

    def test_manual_spotify_source(self):
        from link_dialog import LinkDialog
        from tkinter import ttk
        app=App()
        try:
            app.update()
            d=app.link_window=LinkDialog(app)
            t=n.Track('Title','Band',120,spotify=True)
            d.tracks=[t]
            d.batch=n.Batch(d.tracks,self.bin,'Original','timeline',self.root,1,n.DEFAULT)
            d.batch.errors[1]='No match'
            d.manual_source(0)
            app.update()
            box=d.grab_current().winfo_children()[0]
            field=next(w for w in box.winfo_children() if isinstance(w,ttk.Entry))
            field.insert(0,'https://youtu.be/aaaaaaaaaaa')
            next(w for w in box.winfo_children() if isinstance(w,ttk.Button) and w['style']=='Primary.TButton').invoke()
            saved=json.loads((d.batch.directory/'queue.json').read_text('utf8'))
            self.assertEqual(saved['tracks'][0]['link'],n.YT+'aaaaaaaaaaa')
        finally:
            if app.link_window:app.link_window.close()
            app.destroy()

    def test_restart_preserves_queue(self):
        url='https://music.youtube.com/playlist?list=OLAK5uy_test'
        raw=dict(title='Album - Descent',entries=[dict(id='eRsGyueVLvQ',title=t) for t in ['Intro','Sunday','Sommar']])
        with patch.object(self.c,'yt',return_value=json.dumps(raw)):
            tracks=n.analyse(url,self.bin,self.c)
        self.assertEqual(tracks[1].album,'Descent')
        for target in ['timeline','both','folder','zip']:
            dest=None if target=='timeline' else self.root/('Album.zip' if target=='zip' else target)
            b=n.Batch(tracks,self.bin,'Original',target,dest,1,n.DEFAULT,url)
            def interrupt(bin,t,i,fmt,folder,ctrl,emit):
                if i==1:return self.src
                folder.mkdir(exist_ok=True)
                (folder/'source.webm.part').write_bytes(b'partial')
                ctrl.cancel();ctrl.check()
            with patch.object(n,'download',interrupt),self.assertRaises(n.Stop):b.run(lambda *a:None)
            before=b.paths()[0]
            record=dict(n.read_history())[b.uid]
            with self.assertRaises(RuntimeError):n.Batch.resume(b.uid,record,self.bin)
            b.cleanup(discard=True)
            self.assertTrue(before.exists())
            resumed=n.Batch.resume(b.uid,record,self.bin)
            self.assertEqual(resumed.url,url)
            self.assertEqual(resumed.tracks[1].album,'Descent')
            self.assertEqual((resumed.work/'2/source.webm.part').read_bytes(),b'partial')
            with patch.object(n,'download',return_value=self.src) as get:
                resumed.run(lambda *a:None)
            self.assertEqual([a.args[2] for a in get.call_args_list],[2,3])
            self.assertEqual(resumed.paths()[0],before)
            resumed.cleanup()
            self.assertFalse(resumed.work.exists())
            saved=n.saved_paths(dict(n.read_history())[b.uid])
            if target=='zip':
                with zipfile.ZipFile(saved[0]) as z:self.assertEqual(z.namelist(),['01 - Intro.webm','02 - Sunday.webm','03 - Sommar.webm'])
            else:self.assertEqual(saved,resumed.paths())

    def test_history_window_and_disabled_fields(self):
        import tkinter.ttk as ttk
        app=App();app.update()
        try:
            b=n.Batch([n.Track('Intro',album='Descent')],self.bin,'Original','timeline',None,1,n.DEFAULT)
            b.cleanup()
            app.import_link();app.update();d=app.link_window
            d.history_btn.invoke();app.update()
            h=d.history_dialog
            self.assertEqual(h.tree.item(h.uid,'values')[0],'Descent')
            self.assertTrue(h.resume_btn.instate(['!disabled']))
            with patch.object(d,'run_batch'):
                h.resume();app.update()
            self.assertEqual(d.album.cget('text'),'Descent')
            for w in [d.fmt,d.target,d.parallel]:
                w.configure(state='disabled')
                self.assertEqual(ttk.Style(d).lookup(w.cget('style'),'fieldbackground',w.state()),ui.RAISED)
            d.close()
            app.import_link();app.update();d=app.link_window
            d.history();app.update()
            with patch('download_history.messagebox.askyesno',return_value=True):d.history_dialog.forget()
            self.assertEqual(list(n.read_history()),[])
            d.history_dialog.close()
        finally:
            if app.link_window:app.link_window.close()
            app.destroy()

    def test_storage_defaults(self):
        import storage,archive_import
        p=self.root/'Музична папка'
        storage.set_root(p)
        self.assertEqual(storage.root(),p)
        self.assertEqual(archive_import.cache_root(),p/'ImportedAudio')
        self.assertEqual(Path(storage.initial(None,'Projects')),p/'Projects')
        self.assertEqual(Path(storage.initial(None,'Exports')),p/'Exports')
        tracks=[n.Track('Test',album='A/B')]
        self.assertEqual(n.default_dest(tracks,'zip'),p/'Downloads'/'A_B.zip')
        b=n.Batch(tracks,self.bin,'Original','timeline',None,1,n.DEFAULT)
        self.assertEqual(b.dest,p/'Downloads'/'A_B')
        b.cleanup()
        storage.set_root(self.root/'next')
        restored=n.Batch.resume(b.uid,dict(n.read_history())[b.uid],self.bin)
        self.assertEqual(restored.dest,b.dest)
        restored.cleanup()
        with self.assertRaises(OSError):storage.set_root(self.src)
        self.assertEqual(storage.root(),self.root/'next')

    def test_history_selection(self):
        import storage,download_history
        tracks=[n.Track(t,'Strid',album='Descent') for t in ('Intro','Sunday')]
        b=n.Batch(tracks,self.bin,'Original','both',self.root/'old',1,n.DEFAULT)
        with patch.object(n,'download',return_value=self.src):b.run(lambda *a:None)
        b.cleanup()
        storage.set_root(self.root/'new')
        app=App();app.update()
        try:
            app.history_btn.invoke();app.update()
            h=app.link_window.history_dialog
            h.query.set('Strid Sunday');app.update()
            self.assertEqual(h.uid,b.uid)
            h.filter.current(2);h.render();app.update()
            self.assertIsNone(h.uid)
            h.filter.current(1);h.render();app.update()
            h.tracks.selection_set('2');app.update()
            self.assertEqual(h.pick(),[2])
            h.copy_files()
            for i in range(200):
                app.update();time.sleep(.01)
                if not h.copying:break
            self.assertFalse(h.copying)
            folder=storage.root()/'Downloads'/'Descent'
            self.assertEqual([p.name for p in folder.iterdir()],['02 - Sunday.webm'])
            self.assertEqual((folder/'02 - Sunday.webm').read_bytes(),self.src.read_bytes())
            self.assertTrue(b.results[2].exists())
            h.tracks.selection_set('2');app.update()
            with patch.object(app,'import_selected') as send:
                h.add();send.assert_called_once_with([b.results[2]])
            b.results[1].unlink()
            state,files=download_history.inspect_record(dict(n.read_history())[b.uid])
            self.assertEqual((state,list(files)),(4,[2]))
            app.history_btn.invoke();app.update()
            app.link_window.history_dialog.close()
            self.assertIsNone(app.link_window)
        finally:app.destroy()

    def test_archive_history(self):
        import download_history
        b=n.Batch([n.Track('Intro'),n.Track('Sunday')],self.bin,'Original','zip',self.root/'test.zip',2,n.DEFAULT)
        with patch.object(n,'download',return_value=self.src):b.run(lambda *a:None)
        b.cleanup()
        state,files=download_history.inspect_record(dict(n.read_history())[b.uid])
        self.assertEqual(state,1)
        self.assertEqual(files[2][0].name,'02 - Sunday.webm')
        self.assertEqual(files[1][1],self.src.stat().st_size)


    def test_urls(self):
        for url in ['https://youtube.com.evil/watch?v=eRsGyueVLvQ','file:///etc','--exec','https://a@youtube.com/watch?v=eRsGyueVLvQ']:
            with self.assertRaises(ValueError):n.parse_link(url)
        self.assertEqual(n.parse_link('youtu.be/eRsGyueVLvQ')[0],'single')
        self.assertEqual(n.parse_link('music.youtube.com/playlist?list=OLAKabcd')[0],'playlist')
        self.assertEqual(n.parse_link('open.spotify.com/album/4aawyAB9vmqN3uQ7FjRGTy')[0],'spotify')
        with self.assertRaises(ValueError):n.stem('{title.__class__}',1,n.Track('abc'))

    def test_codecs(self):
        jpg=self.root/'cover.jpg'
        Image.new('RGB',(80,80),'teal').save(jpg)
        def digest(p):
            return self.c.run([self.bin/'ffmpeg.exe','-v','error','-i',p,'-map','0:a:0','-c:a','copy','-f','hash','-'])
        for fmt,codec in zip(n.FORMATS,['opus','mp3','mp3','aac','opus','flac','pcm_f32le']):
            with self.subTest(fmt=fmt):
                out=n.convert(self.bin,self.src,n.Track('Ліс','Test',album='Test',year='2025'),1,fmt,self.c,jpg)
                stream=json.loads(self.c.run([self.bin/'ffprobe.exe','-v','error','-select_streams','a:0','-show_streams','-of','json',out]))['streams'][0]
                self.assertEqual(stream['codec_name'],codec)
                if codec=='opus':self.assertEqual(digest(self.src),digest(out))
                if codec=='mp3':self.assertEqual(int(stream['bit_rate']),1000*int(fmt.split()[1]))

    def test_pause_cancel(self):
        def work():
            self.c.run([self.bin/'ffmpeg.exe','-v','error','-re','-f','lavfi','-i','sine=duration=30','-f','null','-'],progress=lambda *a:None)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(1) as ex:
            future=ex.submit(work)
            try:
                for k in range(2):
                    for _ in range(120):
                        if self.c.live:break
                        time.sleep(.025)
                    self.assertTrue(self.c.live)
                    if k==0:
                        self.c.pause();time.sleep(.25)
                        self.assertFalse(self.c.live)
                        self.c.paused.clear()
            finally:self.c.cancel()
            with self.assertRaises(n.Stop):future.result(timeout=4)
            self.assertFalse(self.c.live)

    def test_album_retry_zip(self):
        tracks=[n.Track(str(i)) for i in range(8)]
        dest=self.root/'album.zip';dest.write_bytes(b'old')
        b=n.Batch(tracks,self.bin,'Original','zip',dest,10,n.DEFAULT)
        self.addCleanup(b.cleanup)
        calls=[]
        def transfer(bin,t,i,*a):
            calls.append(i)
            if i==2 and calls.count(2)==1:raise ConnectionError('offline')
            if i==1:time.sleep(.12)
            return self.src
        with patch.object(n,'download',transfer):
            b.run(lambda *a:None)
            self.assertEqual(b.parallel,3)
            self.assertEqual(list(b.errors),[2]);self.assertEqual(len(b.results),7)
            b.run(lambda *a:None)
        self.assertEqual(len(calls),9)
        self.assertEqual(dest.read_bytes(),b'old')
        with zipfile.ZipFile(b.zipfile) as z:
            self.assertEqual(z.namelist(),[f'{i+1:02} - {i}.webm' for i in range(8)])
            self.assertIsNone(z.testzip())

    def test_close_during_download(self):
        app=App();app.update();app.import_link();d=app.link_window
        ctrl=n.Control()
        d.launch('scan',lambda:ctrl.run([self.bin/'ffmpeg.exe','-v','error','-re','-f','lavfi','-i','sine=duration=30','-f','null','-']),ctrl)
        app.after(350,app.close)
        app.after(6000,app.quit)
        app.mainloop()
        self.assertTrue(ctrl.stop.is_set())
        self.assertFalse(ctrl.live)
        self.assertIsNone(app.link_window)

    def test_dialog_and_timeline(self):
        old=preferences.language,preferences.theme
        app=App()
        try:
            for lang,theme in [('uk','light'),('en','dark'),('uk','dark'),('en','light')]:
                preferences.language,preferences.theme=lang,theme
                ui.palette();app.update();app.import_link();d=app.link_window;app.update()
                with patch.object(d,'clipboard_get',return_value='https://youtu.be/eRsGyueVLvQ'):
                    for ev in ('<Control-v>','<<Paste>>','<Button-3>'):
                        d.entry.delete(0,'end');d.entry.focus_force();app.update()
                        if ev=='<Control-v>':d.entry.event_generate('<KeyPress>',keycode=86,state=4)
                        else:d.entry.event_generate(ev)
                        app.update()
                        self.assertEqual(d.entry.get(),'https://youtu.be/eRsGyueVLvQ')
                d.tracks=[n.Track(str(i),duration=1) for i in range(500)]
                d.select(False);d.press(SimpleNamespace(x=10,y=20));d.press(SimpleNamespace(x=10,y=80))
                d.press(SimpleNamespace(x=100,y=20));d.motion(SimpleNamespace(x=100,y=80));d.release(None)
                chosen=[t for t in d.tracks if t.chosen]
                self.assertEqual([t.title for t in chosen],['1','0'])
                d.yview('moveto',.98);app.update()
                self.assertLess(len(d.cv.find_all()),300)
                if theme=='light' and lang=='en':break
                d.close()
            b=d.batch=n.Batch(chosen,self.bin,'Original','both',self.root,2,n.DEFAULT)
            with patch.object(n,'download',return_value=self.src):b.run(lambda *a:None)
            paths=b.paths();d.complete()
            def poll():
                if app.busy:app.after(40,poll)
                else:app.quit()
            app.after(40,poll);app.after(15000,app.quit);app.mainloop()
            self.assertEqual([c.name for c in app.clips],[p.name for p in paths])
            self.assertTrue(all(len(c.peaks)>0 for c in app.clips))
            app.undo();self.assertFalse(app.clips)
            self.assertTrue(all(p.exists() for p in paths))
        finally:
            preferences.language,preferences.theme=old;ui.palette()
            if app.link_window:app.link_window.close()
            app.destroy()

if __name__=='__main__':unittest.main(verbosity=2)
