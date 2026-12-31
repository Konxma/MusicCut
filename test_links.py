import tempfile, unittest, threading, time, zipfile, json, io, base64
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
            self.assertEqual(h.tree.item(h.uid,'values')[0],'Intro  ·  Descent')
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
            with patch.object(h.tracks,'clipboard_clear'),patch.object(h.tracks,'clipboard_append') as copy:
                h.tracks.event_generate('<<Copy>>')
                copy.assert_called_once_with('Sunday')
                h.tracks.selection_set('1','2')
                h.tracks.event_generate('<<Copy>>')
                copy.assert_called_with('Intro\nSunday')
                h.tracks.selection_set('2')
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
                h.add();send.assert_called_once_with([b.results[2]],origins=[('',b.uid+':2')])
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

    def test_public_links(self):
        import sources
        sc='https://soundcloud.com/user-name/test_song'
        tt='https://www.tiktok.com/@example.user/video/1234567890123456789'
        for url,expected in (('m.soundcloud.com/user-name/test_song?si=1',sc),
                             (tt+'?is_from_webapp=1',tt),('https://soundcloud.com/author/sets/new/',
                                                          'https://soundcloud.com/author/sets/new')):
            self.assertEqual(n.share_url(url),expected)
        for short,long in (('https://on.soundcloud.com/AbcDEF',sc),('https://vm.tiktok.com/abc123/',tt),
                           ('https://vt.tiktok.com/abc123/',tt),('https://www.tiktok.com/t/AbCdef/',tt)):
            with patch.object(sources,'redirect_location',return_value=long+'?track=1'):
                self.assertEqual(sources.expand(*n.parse_link(short),self.c),n.parse_link(long))
            for bad in ('https://localhost/track','https://evil.tiktok.com/@user/video/12345678',
                        'http://soundcloud.com/user/track',short):
                with patch.object(sources,'redirect_location',return_value=bad),self.assertRaises(ValueError):
                    sources.expand(*n.parse_link(short),self.c)
        for bad in ('https://www.tiktok.com.evil/@foo/video/23456789','https://soundcloud.com@local/test/sound',
                    '//soundcloud.com/foo/bar','https://soundcloud.com/x/y/s-token','soundcloud.com/user/likes',
                    'https://tiktok.com/music/song-1234567','soundcloud.com/x/../y','https://vm.tiktok.com/a%2fb',
                    'https://soundcloud.com:123/artist/song','https://tiktok.com/@example'):
            self.assertFalse(n.share_url(bad))
        with self.assertRaises(ValueError):n.single_source(sc)
        self.assertEqual(n.service(sc),'SoundCloud')
        self.assertEqual(n.service(tt),'TikTok')
        self.assertEqual(n.share_url('https://music.youtube.com/watch?v=aaaaaaaaaaa&si=123'),
                         'https://music.youtube.com/watch?v=aaaaaaaaaaa')

    def test_public_metadata_and_download_limits(self):
        sc='https://soundcloud.com/artist/test'
        tt='https://www.tiktok.com/@test/video/1234567890123456789'
        base=dict(id='1234567890123456789',title='Caption',track='Piece',artists=['Music','Author'],
                  duration=4.2,webpage_url=sc,extractor_key='Soundcloud',formats=[dict(format_id='download')])
        with patch.object(self.c,'yt',return_value=json.dumps(base)) as req:
            t=n.analyse(sc,self.bin,self.c)[0]
            self.assertEqual((t.link,t.title,t.artist,t.duration),(sc,'Piece','Music, Author',4.2))
            self.assertIn('--skip-download',req.call_args.args)
        for changes in (dict(availability='needs_auth'),dict(has_drm=True),dict(is_live=True),
                        dict(webpage_url='https://example.com/x/y'),dict(extractor_key='Generic'),
                        dict(formats=[dict(format_id='http_mp3')]),dict(formats=[dict(format_id='download',has_drm=True)])):
            with patch.object(self.c,'yt',return_value=json.dumps(dict(base,**changes))),self.assertRaises(ValueError):
                n.analyse(sc,self.bin,self.c)
        item=dict(base,extractor_key='TikTok',webpage_url=tt,formats=[dict(format_id='download_addr-1')])
        with patch.object(self.c,'yt',return_value=json.dumps(item)):
            self.assertEqual(n.analyse(tt,self.bin,self.c)[0].link,tt)
        for changes in (dict(id='404'),dict(formats=[dict(format_id='audio'),dict(format_id='play')])):
            with patch.object(self.c,'yt',return_value=json.dumps(dict(item,**changes))),self.assertRaises(ValueError):
                n.analyse(tt,self.bin,self.c)
        data=dict(title='Set',entries=[base,None,dict(base,webpage_url=sc+'-2')])
        with patch.object(self.c,'yt',return_value=json.dumps(data)):
            entries=n.analyse('https://soundcloud.com/artist/sets/example',self.bin,self.c)
            self.assertEqual([t.chosen for t in entries],[True,False,True])
            self.assertEqual(entries[2].collection,'Set')

    def test_history_live_timeline_and_links(self):
        import storage
        urls=['https://soundcloud.com/example/one','https://soundcloud.com/example/two']
        tracks=[n.Track(str(i),link=url,collection='Set') for i,url in enumerate(urls)]
        b=n.Batch(tracks,self.bin,'Original','timeline',self.root/'downloads',1,n.DEFAULT,
                  'https://soundcloud.com/example/sets/audio?si=unused')
        with patch.object(n,'download',return_value=self.src):b.run(lambda *a:None)
        b.cleanup()
        app=App(persist=True);app.update()
        try:
            app.download_history();app.update();h=app.link_window.history_dialog
            self.assertIn('SoundCloud',h.head.cget('text'))
            self.assertIn('0 / 2',h.head.cget('text'))
            self.assertEqual(h.url.get(),'https://soundcloud.com/example/sets/audio')
            h.tracks.selection_set('2');app.update()
            self.assertEqual(h.url.get(),urls[1])
            with patch.object(h,'clipboard_clear'),patch.object(h,'clipboard_append') as copy:
                h.copy_link.invoke();copy.assert_called_once_with(urls[1])
                h.tracks.selection_set('1','2');app.update();h.copy_link.invoke()
                copy.assert_called_with('\n'.join(urls))
            h.tracks.selection_set('2');app.update()
            h.import_btn.invoke();self.wait_for_import(app)
            self.assertEqual([c.source_url for c in app.clips],urls[1:])
            app.download_history();app.update();h=app.link_window.history_dialog
            self.assertIn('1 / 2',h.head.cget('text'))
            h.import_btn.invoke();self.wait_for_import(app)
            self.assertEqual([c.source_url for c in app.clips],urls[::-1])
            app.download_history();app.update();h=app.link_window.history_dialog
            self.assertIn('2 / 2',h.head.cget('text'))
            h.import_btn.invoke();app.update()
            self.assertEqual(len(app.clips),2)
            self.assertEqual(app.sel,1)
            with patch.object(app.tree,'clipboard_clear'),patch.object(app.tree,'clipboard_append') as copy:
                app.tree.focus_force();app.update()
                app.tree.event_generate('<KeyPress>',keycode=67,state=5);app.update()
                copy.assert_called_once_with(urls[0])
            app.undo();app.undo()
            self.assertEqual(storage.last_timeline(),[])
            self.assertTrue(all(p.exists() for p in b.paths()))
        finally:
            if app.link_window:app.link_window.history_dialog.close()
            app.destroy()

    def wait_for_import(self,app):
        def poll():
            if app.busy:app.after(40,poll)
            else:app.quit()
        app.after(40,poll);deadline=app.after(15000,app.quit)
        app.mainloop();app.after_cancel(deadline)
        self.assertFalse(app.busy)

    def test_upgrade_restore_and_trim(self):
        import storage
        links=[n.YT+'a'*11,n.YT+'b'*11]
        tracks=[n.Track(str(i),link=link) for i,link in enumerate(links)]
        b=n.Batch(tracks,self.bin,'Original','timeline',self.root/'songs',1,n.DEFAULT,links[0])
        with patch.object(n,'download',return_value=self.src):b.run(lambda *a:None)
        b.cleanup()
        app=App(persist=True);app.update()
        try:
            self.assertFalse(storage.timeline_path().exists())
            app.restore_timeline();self.wait_for_import(app)
            self.assertEqual([c.source_url for c in app.clips],links)
            self.assertTrue(all(c.peaks for c in app.clips))
            app.move_clip(1,0)
            app.start.set('00:00.123');app.end.set('00:00.654');app.bounds()
            cuts=[(c.start,c.end) for c in app.clips]
            self.assertGreater(cuts[0][0],0)
        finally:app.destroy()
        app=App(persist=True);app.update()
        try:
            app.restore_timeline();self.wait_for_import(app)
            self.assertEqual([(c.start,c.end) for c in app.clips],cuts)
            self.assertEqual([c.source_url for c in app.clips],links[::-1])
            app.clear_btn.invoke()
            self.assertEqual(storage.last_timeline(),[])
            app.undo();self.assertEqual(len(app.clips),2)
            app.remove();app.remove()
            self.assertEqual(storage.last_timeline(),[])
            app.restore_timeline();self.assertEqual(app.clips,[])
        finally:app.destroy()

    def test_import_clipboard_and_history_size(self):
        old=preferences.language,preferences.theme
        tt='https://www.tiktok.com/@music/video/1234567891234'
        app=App();app.update()
        try:
            app.import_link();app.update();d=app.link_window
            d.entry.insert(0,tt+'?tracking=unused')
            d.tracks=[n.Track('Clip',link=tt)];d.count();d.paint();app.update()
            with patch.object(d,'clipboard_clear'),patch.object(d,'clipboard_append') as copy:
                d.url_btn.invoke();copy.assert_called_once_with(tt)
                d.press(SimpleNamespace(x=d.copy_bounds()[0]+3,y=42))
                copy.assert_called_with(tt)
                d.cv.focus_force();app.update();d.cv.event_generate('<KeyPress>',keycode=67,state=5);app.update()
                self.assertEqual(copy.call_count,3)
                copy.assert_called_with(tt)
            d.close()
            for lang,theme in [('en','dark'),('uk','light'),('en','light'),('uk','dark')]:
                app.appearance('language',lang);app.appearance('theme',theme)
                app.download_history();app.update();h=app.link_window.history_dialog
                h.geometry('850x550');app.update()
                for widget in [h.import_btn,h.url_field,h.copy_link,h.resume_btn,h.tracks]:
                    self.assertTrue(widget.winfo_ismapped())
                    self.assertLessEqual(widget.winfo_rooty()+widget.winfo_height(),h.winfo_rooty()+h.winfo_height())
                    self.assertLessEqual(widget.winfo_rootx()+widget.winfo_width(),h.winfo_rootx()+h.winfo_width())
                h.close();app.update()
        finally:
            if app.link_window:app.link_window.close()
            app.destroy()
            preferences.language,preferences.theme=old;ui.palette()

    def test_finished_download_on_close(self):
        import storage
        app=App(persist=True);app.update();app.import_link();d=app.link_window
        url='https://soundcloud.com/user/test'
        try:
            b=d.batch=n.Batch([n.Track('Test',link=url)],self.bin,'Original','timeline',self.root/'saved',1,n.DEFAULT,url)
            with patch.object(n,'download',return_value=self.src):b.run(lambda *a:None)
            d.closing=True;app.quit_after_links=True
            with patch.object(app,'close') as finish:
                d.ended('download',None,'cancel')
                app.update_idletasks()
                finish.assert_called_once_with()
            self.assertEqual(storage.last_timeline(),[dict(path=str(b.paths()[0]),source_url=url,history_key=b.uid+':1')])
            self.assertTrue(b.paths()[0].exists())
            self.assertIsNone(app.link_window)
        finally:app.destroy()

    def test_missing_timeline_file(self):
        import storage
        rows=[dict(path=str(self.src)),dict(path=str(self.root/'missing.wav')),dict(path='https://example.com/audio.mp3')]
        storage.save_timeline(rows)
        app=App(persist=True);app.update()
        try:
            app.restore_timeline();self.wait_for_import(app)
            self.assertEqual(len(app.clips),1)
            self.assertIn('2',app.status.get())
            self.assertEqual(storage.last_timeline(),rows)
        finally:app.destroy()

    def test_codecs(self):
        from mutagen.id3 import ID3
        from mutagen.wave import WAVE
        from mutagen.flac import FLAC, Picture
        from mutagen.oggopus import OggOpus
        from mutagen.mp4 import MP4
        from engine import probe
        jpg=self.root/'cover.jpg'
        Image.new('RGB',(80,80),'teal').save(jpg)
        def digest(p):
            return self.c.run([self.bin/'ffmpeg.exe','-v','error','-i',p,'-map','0:a:0','-c:a','copy','-f','hash','-'])
        for fmt,codec in zip(n.FORMATS,['opus','mp3','mp3','aac','opus','flac','pcm_f32le']):
            with self.subTest(fmt=fmt):
                out=n.convert(self.bin,self.src,n.Track('Ліс','Test',album='Test',year='2025'),1,fmt,self.c,jpg)
                stream=json.loads(self.c.run([self.bin/'ffprobe.exe','-v','error','-select_streams','a:0','-show_streams','-of','json',out]))['streams'][0]
                self.assertEqual(stream['codec_name'],codec)
                self.assertEqual(probe(self.bin,out).title,'Ліс')
                if out.suffix=='.m4a':
                    self.assertEqual(MP4(out)['covr'][0],jpg.read_bytes())
                else:
                    if codec=='mp3':
                        tags=ID3(out)
                        self.assertEqual(tags.version[:2],(2,3))
                        pic=tags.getall('APIC')[0]
                    elif codec=='opus':
                        self.assertEqual(out.suffix,'.opus')
                        pic=Picture(base64.b64decode(OggOpus(out)['metadata_block_picture'][0]))
                    elif codec=='flac':pic=FLAC(out).pictures[0]
                    else:pic=WAVE(out).tags.getall('APIC')[0]
                    self.assertEqual(pic.type,3)
                    self.assertEqual(pic.data,jpg.read_bytes())
                if codec=='opus':self.assertEqual(digest(self.src),digest(out))
                if codec=='mp3':self.assertEqual(int(stream['bit_rate']),1000*int(fmt.split()[1]))

    def test_cover_fallback_and_album_cache(self):
        broken='https://i.ytimg.com/broken'
        cover='https://i.scdn.co/large'
        buf=io.BytesIO()
        Image.new('RGB',(1280,720),'teal').save(buf,'PNG')
        track=n.Track('Test',cover=broken,album_cover=cover,spotify=True)
        with patch.object(n,'fetch',side_effect=[b'invalid',buf.getvalue()]) as fetch:
            data=n.track_artwork(track,{},self.c)
            self.assertEqual(Image.open(io.BytesIO(data)).size,(720,720))
            self.assertEqual(n.artwork(cover,self.c),data)
            self.assertEqual(fetch.call_count,2)
        self.assertIsNone(n.artwork('https://localhost/image.png',self.c))
        self.c.cancel()
        with self.assertRaises(n.Stop):n.artwork(cover,self.c)

    def test_spotify_individual_artwork(self):
        def sources(*urls):
            return dict(sources=[dict(url=url,width=w,height=w) for url,w in zip(urls,[64,640])])
        entity=dict(title='Album',coverArt=sources('tiny','album'),
                    trackList=[dict(title='One',coverArt=sources('tiny','song')),dict(title='Two')])
        payload=dict(props=dict(pageProps=dict(state=dict(data=dict(entity=entity)))))
        raw=('<script id="__NEXT_DATA__">'+json.dumps(payload)+'</script>').encode()
        with patch.object(n,'fetch',return_value=raw):
            album=n.spotify('album/example',self.c)
            playlist=n.spotify('playlist/example',self.c)
        self.assertEqual([t.cover for t in album],['song','album'])
        self.assertEqual([t.cover for t in playlist],['song',''])
        self.assertEqual(album[0].album,'Album')
        self.assertEqual(playlist[0].album,'')

    def test_automatic_name_and_copy(self):
        self.root.joinpath('link.json').write_text(json.dumps(dict(template='Last song',fmt='MP3 320 kbps')))
        app=App();app.update()
        self.addCleanup(app.destroy)
        app.import_link();d=app.link_window;app.update()
        self.addCleanup(d.close)
        self.assertEqual(d.pattern.get(),'')
        self.assertEqual(d.fmt.get(),'MP3 320 kbps')
        a=n.Track('Дощ {live}','Гурт - Topic',duration=10)
        b=n.Track('Singer - Track','Singer',duration=5)
        d.tracks=[a];d.count();d.paint();app.update()
        self.assertEqual(d.pattern.get(),'Гурт - Дощ {live}')
        self.assertEqual(n.stem(d.name_template(),1,a),d.pattern.get())
        d.name_value.set('Manual name')
        d.entry.insert(0,'https://youtu.be/aaaaaaaaaaa');d.invalidate()
        self.assertEqual(d.pattern.get(),'')
        d.tracks=[a,b];d.count();d.paint();app.update()
        self.assertEqual(d.pattern.get(),n.DEFAULT)
        self.assertIn('01 - ',d.name_label.cget('text'))
        with patch.object(d,'clipboard_clear'),patch.object(d,'clipboard_append') as copy:
            d.press(SimpleNamespace(x=d.copy_bounds()[0]+3,y=81))
            copy.assert_called_once_with(b.title)
            self.assertEqual(d.tracks,[a,b])
            self.assertIsNone(d.drag)
            d.step_row(-1);d.cv.focus_force();app.update()
            d.cv.event_generate('<KeyPress>',keycode=67,state=4);app.update()
            self.assertEqual(copy.call_count,2)
            copy.assert_called_with(a.title)
        d.press(SimpleNamespace(x=20,y=20))
        self.assertEqual(d.pattern.get(),b.title)
        d.name_value.set('Custom')
        d.auto_btn.invoke()
        self.assertEqual(d.pattern.get(),b.title)
        d.name_value.set('Give this file a name')
        with patch.object(d,'run_batch'),patch.object(n,'default_dest',return_value=self.root/'files'):
            d.begin()
        self.assertEqual(d.batch.names[1],'Give this file a name')
        self.assertEqual(json.loads(d.conf.read_text())['template'],'')
        self.assertEqual(json.loads((d.batch.directory/'queue.json').read_text('utf8'))['template'],'Give this file a name')

    def test_custom_patterns_and_names(self):
        t=n.Track('Song','Artist',album='Record')
        self.assertEqual(n.reusable_template('yesterday'),'')
        self.assertEqual(n.reusable_template('{title.invalid}'),'')
        custom='{artist} - {album} - {title}'
        self.assertEqual(n.reusable_template(custom),custom)
        self.assertEqual(n.stem(n.auto_template([t],custom),1,t),'Artist - Record - Song')
        self.assertEqual(n.auto_template([n.Track('Song')]),'{title}')
        self.assertEqual(n.stem(n.auto_template([t]),1,t),'Artist - Song')
        t.title='Song...'
        self.assertEqual(n.stem(n.auto_template([t]),1,t),'Artist - Song…')
        self.assertEqual(t.title,'Song...')

    def test_editor_clipboard_uses_tags(self):
        from engine import probe
        jpg=self.root/'cover.jpg'
        Image.new('RGB',(128,128),'green').save(jpg)
        title='Назва треку...'
        track=n.Track(title,'Гурт',album='Альбом',year='2025')
        result=n.convert(self.bin,self.src,track,1,'MP3 320 kbps',self.c,jpg)
        app=App()
        self.addCleanup(app.destroy)
        app.clips=[probe(self.bin,result),probe(self.bin,self.src)]
        app.sel=0;app.refresh();app.update()
        with patch.object(app.tree,'clipboard_clear'),patch.object(app.tree,'clipboard_append') as copy:
            app.tree.event_generate('<<Copy>>')
            copy.assert_called_once_with(title)
            app.select(1)
            app.tree.event_generate('<<Copy>>')
            copy.assert_called_with('source')

    def test_download_zip_and_export_cover(self):
        from engine import probe,export_mp3
        from mutagen.id3 import ID3
        from shutil import copyfile
        url='https://i.ytimg.com/test'
        buf=io.BytesIO();Image.new('RGB',(640,480),'green').save(buf,'JPEG')
        tracks=[n.Track(title,'Artist',link=n.YT+'a'*11,album='Album',cover=url) for title in ('Intro','Track')]
        b=n.Batch(tracks,self.bin,'MP3 320 kbps','zip',self.root/'songs.zip',1,n.DEFAULT)
        self.addCleanup(b.cleanup)
        def provide(bin_dir,link,folder,ctrl,emit):
            copyfile(self.src,folder/'source.webm')
            return {'thumbnail':url}
        with patch.object(n,'fetch_audio',side_effect=provide),patch.object(n,'fetch',return_value=buf.getvalue()) as request:
            b.run(lambda *args:None)
        self.assertEqual(b.errors,{})
        self.assertEqual(request.call_count,1)
        with zipfile.ZipFile(b.zipfile) as z:
            self.assertEqual(z.namelist(),['01 - Intro.mp3','02 - Track.mp3'])
            tags=ID3(io.BytesIO(z.read(z.namelist()[0])))
            self.assertEqual(str(tags['TALB']),'Album')
            self.assertEqual(tags.getall('APIC')[0].type,3)
        clips=[probe(self.bin,p) for p in b.paths()]
        clips[0].start=500
        out=self.root/'cut.mp3'
        export_mp3(self.bin,clips[:1],out)
        self.assertEqual(ID3(out).getall('APIC')[0].data,tags.getall('APIC')[0].data)
        self.assertEqual(str(ID3(out)['TIT2']),'Intro')
        export_mp3(self.bin,clips,out)
        self.assertEqual(str(ID3(out)['TALB']),'Album')
        self.assertNotIn('TIT2',ID3(out))
        self.assertEqual(ID3(out).getall('APIC')[0].type,3)
        from mutagen.id3 import TALB
        changed=ID3(clips[1].path)
        changed.add(TALB(encoding=1,text=['Another album']))
        changed.save(clips[1].path)
        export_mp3(self.bin,clips,out)
        self.assertFalse(ID3(out).getall('APIC'))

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
        deadline=app.after(6000,app.quit)
        def close():
            app.after_cancel(deadline)
            app.close()
        app.after(350,close)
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
            app.after(40,poll);deadline=app.after(15000,app.quit);app.mainloop()
            app.after_cancel(deadline)
            self.assertEqual([c.name for c in app.clips],[p.name for p in paths])
            self.assertTrue(all(len(c.peaks)>0 for c in app.clips))
            app.undo();self.assertFalse(app.clips)
            self.assertTrue(all(p.exists() for p in paths))
        finally:
            preferences.language,preferences.theme=old;ui.palette()
            if app.link_window:app.link_window.close()
            app.destroy()

if __name__=='__main__':unittest.main(verbosity=2)
