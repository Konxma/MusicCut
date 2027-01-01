"""Link analysis, bounded downloads and lossless audio remuxing."""
import unicodedata
from collections import OrderedDict
import ctypes as ct
from ctypes import wintypes as wt
from concurrent.futures import ThreadPoolExecutor,as_completed
from dataclasses import dataclass,asdict
from pathlib import Path
import hashlib,io,json,math,os,re,shutil,string,subprocess,tempfile,threading,time,uuid,zipfile
from urllib.parse import urlsplit,parse_qs
from urllib.request import build_opener,HTTPRedirectHandler,Request
import preferences as prefs
import storage,sources
from preferences import tr
from engine import FLAGS,BASE

ROOT=prefs.path.parent
TOOLS=BASE/'bin' if (BASE/'bin/yt-dlp.exe').exists() else BASE.parent.parent/'work/deps'
NODE=TOOLS/'node.exe' if (TOOLS/'node.exe').exists() else Path('C:/Program Files/nodejs/node.exe')
FORMATS=('Original','MP3 320 kbps','MP3 192 kbps','M4A','Opus','FLAC','WAV')
DEFAULT='{num} - {title}'
YT='https://www.youtube.com/watch?v='
LIMIT=500

@dataclass(eq=False)
class Track:
    title:str
    artist:str=''
    duration:float=0
    link:str=''
    cover:str=''
    album:str=''
    year:str=''
    spotify:bool=False
    chosen:bool=True
    reason:str=''
    collection:str=''
    album_cover:str=''
    media_id:str=''
    page:str=''
    custom_picture:str=''

def parse_link(text):
    text=text.strip()
    if len(text)>4096 or re.search(r'[\s\\\x00-\x1f]',text):raise ValueError(tr('Invalid URL','Некоректне посилання'))
    if '://' not in text:text='https://'+text
    u=urlsplit(text);host=u.hostname or ''
    invalid=ValueError(tr('Paste a YouTube, Spotify, SoundCloud or TikTok link.','Встав посилання на YouTube, Spotify, SoundCloud або TikTok.'))
    if u.scheme not in ('https','http') or u.netloc.lower()!=host:raise invalid
    other=sources.provider_link(u)
    if other:return other
    if host in sources.HOSTS[sources.TT]:
        raise ValueError(tr('Use Share → Copy link on an individual TikTok video.','Відкрий відео TikTok і вибери «Поділитися» → «Копіювати посилання».'))
    if host=='open.spotify.com':
        m=re.fullmatch(r'/(?:intl-[\w-]+/)?(track|album|playlist)/([a-zA-Z0-9]{22})/?',u.path)
        if not m:raise invalid
        return 'spotify','/'.join(m.groups())
    if host not in ('youtu.be','youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'):raise invalid
    q=parse_qs(u.query)
    pl=q.get('list',[''])[0]
    if pl and u.path in ('/playlist','/watch','/browse','/') and re.fullmatch(r'[\w-]{4,200}',pl,re.ASCII):
        if pl.startswith('RD') and 'v' in q:pass
        else:return 'playlist','https://www.youtube.com/playlist?list='+pl
    if host=='music.youtube.com' and re.fullmatch(r'/browse/MPRE[\w-]+',u.path):
        return 'album','https://music.youtube.com'+u.path
    vid=u.path.strip('/') if host=='youtu.be' else q.get('v',[''])[0] if u.path=='/watch' else u.path.split('/')[-1] if u.path.startswith(('/shorts/','/embed/','/live/')) else ''
    if not re.fullmatch('[a-zA-Z0-9_-]{11}',vid):raise invalid
    return 'single',YT+vid

def share_url(url):
    """A shareable page only. Never return a stream, credentials or tracking parameters."""
    if not isinstance(url,str) or not url:return ''
    try:kind,ref=parse_link(url)
    except ValueError:return ''
    if kind=='spotify':return 'https://open.spotify.com/'+ref
    if urlsplit(url if '://' in url else 'https://'+url).hostname=='music.youtube.com':
        return ref.replace('www.youtube.com','music.youtube.com')
    return ref

def track_url(t,fallback=''):
    return share_url(t.get('page')) or share_url(t.get('link')) or share_url(fallback)

def service(url,spotify=False):
    if spotify:return 'Spotify → YouTube'
    try:kind,_=parse_link(url or '')
    except (ValueError,AttributeError):return ''
    if kind in (sources.SC,'sc-set','sc-short'):return 'SoundCloud'
    if kind in (sources.TT,'tt-short'):return 'TikTok'
    if kind=='spotify':return 'Spotify'
    return 'YouTube Music' if 'music.youtube.com' in url.lower() else 'YouTube'

class Stop(Exception):pass

# Windows Job objects include the yt-dlp launcher, its worker and JS runtime.
class Job:
    def __init__(self,p):
        k=ct.WinDLL('kernel32',use_last_error=True)
        k.CreateJobObjectW.restype=wt.HANDLE
        for f in (k.CloseHandle,k.AssignProcessToJobObject,k.TerminateJobObject,k.SetInformationJobObject):
            f.restype=wt.BOOL
        k.AssignProcessToJobObject.argtypes=[wt.HANDLE,wt.HANDLE]
        self.k=k;self.h=wt.HANDLE(k.CreateJobObjectW(None,None))
        info=(ct.c_uint32*36)()
        info[4]=0x2000
        if not self.h or not k.SetInformationJobObject(self.h,9,ct.byref(info),144) or not k.AssignProcessToJobObject(self.h,int(p._handle)):
            self.close()
            if p.poll() is None:
                p.kill();p.wait()
                raise OSError('Windows Job assignment failed')
    def close(self):
        if self.h:self.k.CloseHandle(self.h);self.h=None

class Control:
    def __init__(self):
        self.stop=threading.Event();self.paused=threading.Event()
        self.lock=threading.Lock();self.live={}
        self.art_cache=CoverCache()
    def check(self):
        if self.stop.is_set():raise Stop()
    def wait(self):
        while self.paused.is_set() and not self.stop.wait(.12):pass
        self.check()
    def interrupt(self,all_jobs=False):
        with self.lock:
            for p,(job,transfer) in list(self.live.items()):
                if transfer or all_jobs:job.close()
    def cancel(self):
        self.stop.set();self.interrupt(True)
    def pause(self):
        self.paused.set();self.interrupt()
    def run(self,args,progress=None,timeout=150,cwd=None,binary=False,env=None):
        while True:
            self.wait()
            with self.lock:
                self.check()
                p=subprocess.Popen([str(a) for a in args],cwd=cwd,env=env,creationflags=FLAGS,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE if binary else subprocess.STDOUT,encoding=None if binary else 'utf8',errors=None if binary else 'replace')
                job=Job(p);self.live[p]=(job,progress is not None)
            timed_out=threading.Event()
            def expire(p=p,job=job,timed_out=timed_out):
                with self.lock:
                    if p in self.live:timed_out.set();job.close()
            timer=threading.Timer(timeout,expire);timer.daemon=True;timer.start()
            lines=[]
            try:
                if binary:
                    output,err=p.communicate()
                    self.check()
                    if p.returncode:raise RuntimeError(err.decode('utf8','replace')[-500:])
                    return output
                with p.stdout:
                    for line in p.stdout:
                        if progress and line.startswith('MC|'):
                            try:progress(*map(number,line.strip().split('|')[1:]))
                            except (TypeError,ValueError):pass
                        else:lines.append(line)
                code=p.wait()
            finally:
                timer.cancel()
                with self.lock:
                    aborted=not job.h
                    self.live.pop(p,None);job.close()
                p.wait()
            self.check()
            if aborted and progress and not timed_out.is_set():continue
            if aborted:raise TimeoutError(tr('Connection timed out','Перевищено час очікування'))
            if code:raise RuntimeError((''.join(lines).strip() or f'Exit {code}')[-480:])
            return ''.join(lines)
    def yt(self,bin_dir,*args,**kwargs):
        exe=ROOT/'tools/yt-dlp.exe'
        if not exe.exists():exe=TOOLS/'yt-dlp.exe'
        with tempfile.TemporaryDirectory(prefix='mc-yt-',ignore_cleanup_errors=True) as tmp:
            kwargs['env']=dict(os.environ,TEMP=tmp,TMP=tmp)
            return self.run([exe,'--ignore-config','--no-cache-dir','--no-color','--encoding','utf-8','--no-warnings','--no-remote-components','--no-js-runtimes','--js-runtimes','node:'+str(NODE),'--ffmpeg-location',bin_dir,'--socket-timeout','15','--retries','2','--fragment-retries','2','--extractor-retries','1','--abort-on-unavailable-fragments','--no-geo-bypass',*args],**kwargs)
def number(n):
    try:
        v=float(n);return v if math.isfinite(v) and v>0 else 0
    except (ValueError,TypeError):return 0


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a):return None

def fetch(url,limit,ctrl,hosts,timeout=12,redirect=False):
    ctrl.check()
    u=urlsplit(url)
    if u.scheme!='https' or not any(u.netloc==h or u.netloc.endswith('.'+h) for h in hosts):raise ValueError('Unsupported host')
    # Keep cancellation responsive even during DNS and TLS negotiation.
    from concurrent.futures import Future
    response=Future()
    def reader():
        try:response.set_result(read_url(url,limit,ctrl,timeout,redirect))
        except Exception as exc:response.set_exception(exc)
    threading.Thread(target=reader,daemon=True).start()
    deadline=time.monotonic()+timeout*3
    while not response.done():
        if ctrl.stop.wait(.08):raise Stop()
        if time.monotonic()>deadline:raise TimeoutError('HTTP timeout')
    ctrl.check()
    return response.result()

def read_url(url,limit,ctrl,timeout,redirect):
    client=build_opener() if redirect else build_opener(NoRedirect)
    with client.open(Request(url,headers={'User-Agent':'MusicCut/1.9','Accept-Language':'en'}),timeout=timeout) as resp:
        data=bytearray()
        while True:
            ctrl.check();part=resp.read(65536)
            if not part:break
            data.extend(part)
            if len(data)>limit:raise ValueError('Response too large')
    return bytes(data)

def update(ctrl):
    api='https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest'
    release=json.loads(fetch(api,3000000,ctrl,['api.github.com']))
    asset=next(a for a in release['assets'] if a['name']=='yt-dlp.exe')
    url=asset['browser_download_url']
    if not url.startswith('https://github.com/yt-dlp/yt-dlp/releases/download/'):raise ValueError('Bad release URL')
    data=fetch(url,100*1024**2,ctrl,['github.com'],35,True)
    if 'sha256:'+hashlib.sha256(data).hexdigest()!=asset['digest']:raise ValueError('SHA-256 mismatch')
    dest=ROOT/'tools/yt-dlp.exe';dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_name(uuid.uuid4().hex+'.tmp')
    try:
        tmp.write_bytes(data);ctrl.check();os.replace(tmp,dest)
    finally:tmp.unlink(missing_ok=True)
    return release['tag_name']

def best_image(images):
    if isinstance(images,dict):images=images.get('sources') or [images]
    if not isinstance(images,list):return ''
    def rank(item):
        w,h=number(item.get('width')),number(item.get('height'))
        return (w==h and w>=320,min(w,h))
    valid=(x for x in reversed(images) if isinstance(x,dict) and isinstance(x.get('url'),str) and x['url'])
    return max(valid,key=rank,default={}).get('url','')

def spotify_cover(item):
    album=item.get('albumOfTrack') or item.get('album') or {}
    if not isinstance(album,dict):album={}
    return (best_image(item.get('coverArt')) or best_image(album.get('coverArt')) or
            best_image((item.get('visualIdentity') or {}).get('image')) or best_image(item.get('images')))

def spotify(ref,ctrl):
    raw=fetch('https://open.spotify.com/embed/'+ref,10_000_000,ctrl,['open.spotify.com'])
    m=re.search(rb'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>',raw,re.S)
    if not m:raise ValueError(tr('No public Spotify track list','Немає публічного списку Spotify'))
    entity=json.loads(m[1])['props']['pageProps']['state']['data']['entity']
    items=[entity] if ref.startswith('track/') else entity.get('trackList',[])
    album=ref.startswith('album/')
    # A playlist mosaic is not the album cover of its individual tracks.
    cover=spotify_cover(entity) if album else ''
    result=[]
    for t in items:
        if not t or not t.get('title'):continue
        info=entity if album else t.get('albumOfTrack') or t.get('album') or {}
        if not isinstance(info,dict):info={'name':str(info)}
        result.append(Track(t['title'],t.get('subtitle') or ', '.join(a['name'] for a in t.get('artists',[])),
                            number(t.get('duration'))/1000,cover=spotify_cover(t) or cover,
                            album=info.get('name') or info.get('title') or '',year=str(info.get('releaseDate') or '')[:4],
                            spotify=True,collection=entity.get('title','') if not ref.startswith('track/') else '',album_cover=cover))
        uri=str(t.get('uri') or t.get('id') or '').removeprefix('spotify:track:')
        result[-1].page=share_url('https://open.spotify.com/track/'+uri)
    return result

def thumb(t):
    images=t.get('thumbnails') or []
    square=[a for a in images if isinstance(a,dict) and number(a.get('width'))>=320 and a.get('width')==a.get('height')]
    return best_image(square) or t.get('thumbnail') or best_image(images)
def artist(t):
    return t.get('artist') or ', '.join(a for a in t.get('artists') or [] if isinstance(a,str)) or t.get('channel') or t.get('uploader') or ''

def provider_tracks(kind,ref,bin_dir,ctrl):
    if kind in sources.SHORT:kind,ref=sources.expand(kind,ref,ctrl)
    is_set=kind=='sc-set'
    provider=sources.SC if is_set else kind
    options=['--no-flat-playlist','--ignore-errors','--playlist-end',str(LIMIT+1)] if is_set else ['--no-playlist']
    raw=ctrl.yt(bin_dir,'-J','--skip-download','--no-check-formats','--ignore-no-formats-error',
                *sources.extractors(provider),*options,'--',ref,timeout=900 if is_set else 120)
    data=json.loads(raw)
    entries=data.get('entries',[]) if is_set else [data]
    if len(entries)>LIMIT:raise ValueError(tr('Select up to 500 tracks.','Вибери до 500 треків.'))
    collection=data.get('title','') if is_set else ''
    cover=thumb(data) if is_set else ''
    tracks=[]
    for item in entries:
        ctrl.check()
        item=item or {}
        page=share_url(item.get('webpage_url') or ('' if is_set else ref))
        expected=bool(page and parse_link(page)[0]==provider)
        if not is_set and page!=ref:
            # The service may canonicalize a TikTok share URL to the creator's profile.
            expected=expected and provider==sources.TT and page.rsplit('/',1)[-1]==ref.rsplit('/',1)[-1]
        ok=(expected and sources.check_item(provider,item,page)
            and any(sources.eligible(provider,f) for f in item.get('formats') or []))
        title=item.get('track') or item.get('title') or tr('Unavailable','Недоступно')
        tracks.append(Track(title,artist(item),number(item.get('duration')),page if expected else '',
                            thumb(item) or cover,item.get('album') or collection,
                            str(item.get('release_year') or item.get('upload_date') or '')[:4],
                            chosen=ok,reason='' if ok else tr('Unavailable','Недоступно'),
                            collection=collection,album_cover=cover,media_id=str(item.get('id') or '')))
    if tracks and not any(t.chosen for t in tracks):raise ValueError(sources.unavailable(provider))
    return tracks

def analyse(url,bin_dir,ctrl):
    kind,ref=parse_link(url)
    if kind=='spotify':tracks=spotify(ref,ctrl)
    elif kind in (*sources.DIRECT,*sources.SHORT,'sc-set'):tracks=provider_tracks(kind,ref,bin_dir,ctrl)
    else:
        if kind=='album':
            page=fetch(ref,12_000_000,ctrl,['music.youtube.com']).decode('utf8','replace')
            m=re.search(r'list=(OLAK5uy_[\w-]+)',page)
            if not m:m=re.search(r'(OLAK5uy_[a-zA-Z0-9_-]{20,})',page)
            if not m:raise ValueError(tr('Use Share album → Copy link.','Скористайся «Поділитися альбомом → Копіювати посилання».'))
            ref='https://www.youtube.com/playlist?list='+m[1]
        data=json.loads(ctrl.yt(bin_dir,'-J','--flat-playlist','--ignore-no-formats-error','--playlist-end','501','--',ref,timeout=300))
        items=data.get('entries',[data]);tracks=[]
        collection=(data.get('title') or '') if 'entries' in data else ''
        is_album='list=OLAK' in ref or kind=='album'
        album_cover=thumb(data) if is_album else ''
        if is_album:collection=re.sub(r'^(?:Album|Альбом)\s*[-:–—]\s*','',collection,flags=re.I)
        for t in items:
            t=t or {};vid=t.get('id','');title=t.get('track') or t.get('title') or '—'
            ok=bool(re.fullmatch('[A-Za-z0-9_-]{11}',vid)) and t.get('availability') not in ('private','premium_only','subscriber_only','needs_auth') and title.lower() not in ('[private video]','[deleted video]') and t.get('live_status') not in ('is_live','is_upcoming')
            tracks.append(Track(title,artist(t),number(t.get('duration')),YT+vid if ok else '',thumb(t),t.get('album') or (collection if is_album else '') or '',str(t.get('release_year') or t.get('upload_date') or '')[:4],False,ok,'' if ok else tr('Unavailable','Недоступно')))
            tracks[-1].collection=collection
            tracks[-1].album_cover=album_cover
            tracks[-1].cover=tracks[-1].cover or album_cover
            if ok and 'music.youtube.com' in url.lower():
                tracks[-1].page=tracks[-1].link.replace('www.youtube.com','music.youtube.com')
    if not tracks:raise ValueError(tr('No public tracks found','Публічних треків не знайдено'))
    if len(tracks)>LIMIT:raise ValueError(tr('Select a list of up to 500 tracks.','Вибери список до 500 треків.'))
    return tracks

def terms(text):
    text=unicodedata.normalize('NFKD',text.casefold())
    text=''.join(x for x in text if not unicodedata.combining(x))
    text=re.sub(r'\b(?:ver(?:sion)?|v)\.?\s*(\d+)\b',r'version \1',text)
    return re.findall(r'[^\W_]+',text)

def score_match(track,item):
    vid=item.get('id') or ''
    if not re.fullmatch('[A-Za-z0-9_-]{11}',vid):return
    if item.get('availability') in ('private','premium_only','subscriber_only','needs_auth') or item.get('has_drm') or item.get('is_live') or item.get('live_status') in ('is_live','is_upcoming'):return
    duration=number(item.get('duration'))
    delta=abs(duration-track.duration) if track.duration else 0
    if track.duration and (not duration or delta>min(14,max(4,track.duration*.04))):return
    title=terms(item.get('title') or '')
    channel=terms(artist(item))
    who=set(terms(track.artist.split(',')[0]))
    want=terms(track.title)
    got=set(title)
    if not want or not who or not who.issubset(got|set(channel)):return
    if 'full' in got and 'album' in got and 'album' not in want:return
    # A version number, demo or live designation is part of the recording identity.
    variants={'cover','remix','karaoke','slowed','nightcore','live','sped','instrumental','demo','acoustic','rehearsal','extended','loop','reaction','tutorial','reverb','remaster','remastered','edit','unplugged','ai'}
    if (got-who)&variants != (set(want)-who)&variants:return
    def versions(words):
        return [x for i,x in enumerate(words) if i and words[i-1]=='version' and x.isdigit()]
    if versions(want)!=versions(title):return
    if set(want)=={'version'} and 'version' not in got:return
    required=set(want)-{'version'} if 'demo' in want else set(want)
    if not required.issubset(got):return
    topic=channel[-1:]==['topic'] and who.issubset(channel)
    official=who.issubset(channel)
    extra=got-set(want)-who-{'official','audio','video','lyrics','lyric','hd','hq','visualizer','music'}
    if extra and len(required)<=2 and not extra.issubset(set(terms(track.album))|{'dsbm','sub','version'}):return
    return (0 if topic else 1 if official else 2, len(extra),delta)

def candidates(track,bin_dir,ctrl,exclude=()):
    seen=set(exclude)
    simple=' '.join(terms(track.title))
    queries=[track.artist+' '+simple,track.artist+' '+track.title+' '+track.album,
             track.artist+' '+simple+' official audio']
    for query in dict.fromkeys(' '.join(q.split())[:200] for q in queries):
        ctrl.wait()
        results=json.loads(ctrl.yt(bin_dir,'-J','--flat-playlist','--','ytsearch12:'+query,timeout=60))
        options=[]
        for item in results.get('entries') or []:
            if not item or item.get('id') in seen:continue
            rank=score_match(track,item)
            if rank is not None:options.append((rank,item['id']))
        for rank,vid in sorted(options):
            if vid in seen:continue
            seen.add(vid)
            yield YT+vid

def match(track,bin_dir,ctrl):
    url=next(candidates(track,bin_dir,ctrl),None)
    if not url:raise ValueError(tr('No matching recording on YouTube','Не знайдено відповідної версії на YouTube'))
    return url

class CoverCache:
    """Share the actual JPEG between preview and saving. Bound memory for long lists."""
    def __init__(self):
        self.lock=threading.Lock()
        self.images=OrderedDict()
        self.size=0
    def get(self,url):
        with self.lock:
            if url in self.images:
                self.images.move_to_end(url)
                return self.images[url]
    def put(self,url,image):
        with self.lock:
            self.size-=len(self.images.pop(url,b''))
            self.images[url]=image
            self.size+=len(image)
            while self.size>20*1024**2 or len(self.images)>128:
                self.size-=len(self.images.popitem(last=False)[1])

def artwork(url,ctrl):
    if not url:return None
    ctrl.check()
    cached=ctrl.art_cache.get(url)
    if cached:return cached
    from PIL import Image,ImageOps
    try:
        data=fetch(url,4_000_000,ctrl,['ytimg.com','googleusercontent.com','ggpht.com','scdn.co','spotifycdn.com',*sources.ART_HOSTS],6)
        with Image.open(io.BytesIO(data),formats=('JPEG','PNG','WEBP')) as im:
            if im.width*im.height>16_000_000 or min(im.size)<32:return None
            # Topic videos place square artwork in the centre of a wide frame.
            edge=min(1000,*im.size)
            square=ImageOps.fit(ImageOps.exif_transpose(im).convert('RGB'),(edge,edge),Image.Resampling.LANCZOS)
            out=io.BytesIO()
            square.save(out,'JPEG',quality=93)
            image=out.getvalue()
            ctrl.check()
            ctrl.art_cache.put(url,image)
            return image
    except Stop:raise
    except Exception:return None

def chosen_picture(digest):
    if not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest):
        raise ValueError(tr('Invalid cover reference.','Неправильне посилання на обкладинку.'))
    path=ROOT/'Covers'/('selected-'+digest+'.jpg')
    with path.open('rb') as f:data=f.read(10*1024**2+1)
    if hashlib.sha256(data).hexdigest()!=digest or len(data)>10*1024**2:
        raise ValueError(tr('Cover has changed. Choose it again.','Зображення змінено. Вибери його ще раз.'))
    return data

def store_picture(image):
    folder=ROOT/'Covers'
    folder.mkdir(parents=True,exist_ok=True)
    digest=hashlib.sha256(image).hexdigest()
    path=folder/('selected-'+digest+'.jpg')
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(image);f.close()
            tmp.replace(path)
        finally:
            f.close();tmp.unlink(missing_ok=True)
    return digest

def track_artwork(t,data,ctrl):
    if t.custom_picture:
        ctrl.check()
        return chosen_picture(t.custom_picture)
    urls=[t.cover,t.album_cover,thumb(data)] if t.spotify else [thumb(data),t.cover,t.album_cover]
    urls.append(data.get('thumbnail'))
    urls.extend(x.get('url') for x in reversed(data.get('thumbnails') or []) if isinstance(x,dict))
    choices=dict.fromkeys(url for url in urls if isinstance(url,str) and url)
    for url in list(choices)[:4]:
        image=artwork(url,ctrl)
        if image:return image

def reusable_template(template):
    """Only real naming patterns are preferences. Literal names belong to one queue."""
    if not isinstance(template,str):return ''
    try:
        stem(template,1,Track('Track'))
        if any(k in ('title','num') for _,k,_,_ in string.Formatter().parse(template)):
            return template
    except ValueError:pass
    return ''

def auto_template(tracks,preferred=''):
    if preferred and preferred!=DEFAULT:return preferred
    if len(tracks)!=1:return DEFAULT
    t=tracks[0]
    who=re.sub(r'\s*-\s*Topic$','',t.artist,flags=re.I).strip()
    name=t.title.strip().casefold()
    if not who or re.match(re.escape(who.casefold())+r'(?:\s*[-–—:|]|$)',name):
        return '{title}'
    return '{artist} - {title}'

def stem(template,n,t):
    for literal,key,fmt,conv in string.Formatter().parse(template):
        if key is not None and (key not in {'num','title','artist','album','year'} or fmt or conv):
            raise ValueError(tr('Use {num}, {artist}, {album}, {year}, {title}','Доступні {num}, {artist}, {album}, {year}, {title}'))
    value=template.format(num=f'{n:02d}',title=t.title,artist=re.sub(r'\s*-\s*Topic$','',t.artist,flags=re.I),album=t.album,year=t.year)
    value=re.sub(r'[\u200b\ufeff]','',value)
    value=re.sub(r'\.{3,}\s*$','…',value)
    value=re.sub(r'[\x00-\x1f<>:"/\\|?*]','_',value).strip(' .')[:110].rstrip(' .')
    if re.match(r'(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)',value):value='_'+value
    return value or f'{n:02d}'

def publish(src,dest,ctrl):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False,suffix='.part') as out:
        tmp=Path(out.name)
        try:
            with open(src,'rb') as inp:
                while block:=inp.read(1024**2):
                    ctrl.check();out.write(block)
            out.close();ctrl.check()
            for i in range(100000):
                candidate=dest if not i else dest.with_stem(f'{dest.stem} ({i+1})')
                try:
                    if os.name=='nt':tmp.rename(candidate)
                    else:os.link(tmp,candidate)
                    return candidate
                except FileExistsError:continue
            raise FileExistsError(dest)
        finally:
            out.close();tmp.unlink(missing_ok=True)

def embed_cover(out,cover,track=None,n=None):
    """Write native picture fields after muxing, without changing the audio stream."""
    from mutagen.flac import Picture,FLAC
    from mutagen.id3 import APIC,ID3,ID3NoHeaderError,TIT2,TPE1,TALB,TRCK,TDRC
    from PIL import Image
    data=cover.read_bytes()
    ext=out.suffix.lower()
    if ext in ('.mp3','.wav','.aif','.aiff','.aifc'):
        if ext=='.mp3':
            try:tags=ID3(out)
            except ID3NoHeaderError:tags=ID3()
        else:
            if ext=='.wav':
                from mutagen.wave import WAVE
                wave=WAVE(out)
            else:
                from mutagen.aiff import AIFF
                wave=AIFF(out)
            if wave.tags is None:wave.add_tags()
            tags=wave.tags
        if track:
            for field,value in [(TIT2,track.title),(TPE1,track.artist),(TALB,track.album),(TRCK,n),(TDRC,track.year)]:
                if value:tags.add(field(encoding=1,text=[str(value).replace('\0','')[:500]]))
        other=[p for p in tags.getall('APIC') if p.type!=3]
        desc='Cover'
        while any(p.desc==desc for p in other):desc+=' '
        tags.setall('APIC',other+[APIC(encoding=0,mime='image/jpeg',type=3,desc=desc,data=data)])
        ver=3 if track or tags.version[1]==3 else 4
        if ver==3:tags.update_to_v23()
        if ext=='.mp3':tags.save(out,v2_version=ver)
        else:wave.save(v2_version=ver)
    elif ext in ('.m4a','.mp4','.alac'):
        from mutagen.mp4 import MP4, MP4Cover
        audio=MP4(out)
        if audio.tags is None:audio.add_tags()
        audio['covr']=[MP4Cover(data,imageformat=MP4Cover.FORMAT_JPEG)]
        audio.save()
    elif ext in ('.opus','.ogg','.flac'):
        pic=Picture();pic.type=3;pic.mime='image/jpeg';pic.data=data
        with Image.open(io.BytesIO(data)) as im:
            pic.width,pic.height=im.size
        pic.depth=24
        if ext=='.flac':
            audio=FLAC(out)
            other=[p for p in audio.pictures if p.type!=3]
            audio.clear_pictures();audio.add_picture(pic)
            for p in other:audio.add_picture(p)
        else:
            import base64
            import mutagen
            audio=mutagen.File(out)
            if audio is None:raise ValueError(tr('Invalid Ogg audio','Некоректний файл Ogg'))
            if audio.tags is None:audio.add_tags()
            audio['metadata_block_picture']=[base64.b64encode(pic.write()).decode('ascii')]
        audio.save()
    else:raise ValueError(tr('This format does not support cover tags.','Формат не підтримує теги обкладинки.'))

def convert(bin_dir,source,track,n,fmt,ctrl,cover=None):
    probe=json.loads(ctrl.run([bin_dir/'ffprobe.exe','-v','error','-select_streams','a:0','-show_entries','stream=codec_name,bit_rate','-of','json',source]))
    stream=probe['streams'][0];codec=stream['codec_name']
    ext={'Original':{'aac':'m4a','opus':'webm','vorbis':'webm','mp3':'mp3','flac':'flac','alac':'m4a'}.get(codec,'mka'),'M4A':'m4a','Opus':'opus','FLAC':'flac','WAV':'wav'}.get(fmt,'mp3')
    if fmt=='Original' and codec.startswith('pcm_') and source.suffix.lower()=='.wav':ext='wav'
    # WebM silently discards attachments. Ogg carries the same packets and a front cover.
    if cover and ext=='webm':ext='opus' if codec=='opus' else 'ogg'
    out=source.with_name('audio.'+ext)
    args=[bin_dir/'ffmpeg.exe','-nostdin','-v','error','-y','-i',source]
    args+=['-map','0:a:0','-map_metadata','-1','-map_chapters','-1']
    if fmt=='Original' or (fmt=='M4A' and codec in ('aac','alac')) or (fmt=='Opus' and codec=='opus') or (fmt=='FLAC' and codec=='flac') or (ext=='mp3' and codec=='mp3' and number(stream.get('bit_rate'))==int(fmt.split()[1])*1000):
        args+=['-c:a','copy']
    elif ext=='mp3':args+=['-c:a','libmp3lame','-b:a',fmt.split()[1]+'k']
    elif ext=='m4a':args+=['-c:a','aac','-b:a','256k']
    elif ext=='opus':args+=['-c:a','libopus','-b:a','160k']
    elif ext=='flac':args+=['-c:a','flac','-sample_fmt','s32','-bits_per_raw_sample','24']
    else:args+=['-c:a','pcm_f32le','-rf64','auto']
    for key,value in dict(title=track.title,artist=track.artist,album=track.album,track=n,date=track.year).items():
        if value:args+=['-metadata',key+'='+str(value).replace('\0','')[:500]]
    if ext=='mp3':args+=['-id3v2_version','3']
    if cover and ext=='mka':
        args+=['-attach',cover,'-metadata:s:t','mimetype=image/jpeg','-metadata:s:t','filename=cover.jpg']
    ctrl.run(args+[out],timeout=3600)
    ctrl.wait()
    if cover and ext!='mka':embed_cover(out,cover,track,n)
    return out

def single_source(url):
    kind,canonical=parse_link(url)
    if kind!='single':raise ValueError(tr('Use a link to one YouTube video.','Вкажи посилання на одне відео YouTube.'))
    return canonical

def fetch_audio(bin_dir,url,folder,ctrl,emit):
    def report(done,total,estimate,speed,eta):
        emit(tr('Downloading','Завантаження'),min(.94,.94*done/max(total or estimate,1)),speed,eta)
    emit(tr('Connecting','З’єднання'),0,0,0)
    kind,url=parse_link(url)
    if kind not in ('single',*sources.DIRECT):raise ValueError('Expected a single track')
    extra=sources.extractors(kind) if kind in sources.DIRECT else []
    choice=sources.selector(kind) if extra else 'bestaudio/best'
    (folder/'source.info.json').unlink(missing_ok=True)
    try:
        ctrl.yt(bin_dir,*extra,'--no-playlist','--no-simulate','--match-filter','!is_live & !has_drm','--continue','--write-info-json','--no-write-playlist-metafiles','--newline','--progress','--progress-delta','0.35','--progress-template','download:MC|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s','-f',choice,'-o','source.%(ext)s','--',url,progress=report,timeout=7200,cwd=folder)
    except RuntimeError as error:
        if extra and 'requested format is not available' in str(error).lower():
            raise ValueError(sources.unavailable(kind)) from error
        raise
    ctrl.wait()
    if not (folder/'source.info.json').is_file():
        raise ValueError(tr('No available audio stream','Немає доступного аудіопотоку'))
    data=json.loads((folder/'source.info.json').read_text('utf8'))
    if data.get('is_live') or data.get('has_drm'):raise ValueError(tr('Protected or live stream','Захищений або прямий ефір'))
    if extra:
        if not sources.check_item(kind,data,url) or not sources.eligible(kind,data):
            raise ValueError(sources.unavailable(kind))
    elif data.get('id')!=url[-11:]:raise ValueError('Unexpected video ID')
    return data

def download(bin_dir,t,n,fmt,folder,ctrl,emit):
    from dataclasses import replace
    ctrl.wait();folder.mkdir(exist_ok=True,parents=True)
    if t.spotify and not t.link:
        emit(tr('Matching','Пошук'),0,0,0)
        urls=candidates(t,bin_dir,ctrl)
    else:
        kind,ref=parse_link(t.link)
        if kind not in ('single',*sources.DIRECT) or (t.spotify and kind!='single'):
            raise ValueError(tr('Expected one track','Потрібне посилання на окремий трек'))
        urls=iter([ref])
    failure=None
    # Each candidate owns its partial files. Never resume a different recording.
    for attempt in range(3):
        ctrl.wait()
        url=next(urls,None)
        if not url:break
        dest=folder/url[-11:] if t.spotify else folder
        dest.mkdir(exist_ok=True)
        if attempt:emit(tr('Alternative','Інший запис'),0,0,0)
        try:
            data=fetch_audio(bin_dir,url,dest,ctrl,emit)
            if t.media_id and str(data.get('id'))!=t.media_id:
                raise ValueError(tr('The track changed. Analyze the link again.','Трек змінився. Проаналізуй посилання ще раз.'))
            if t.spotify and not t.link and score_match(t,data) is None:
                raise ValueError(tr('Recording differs from Spotify metadata','Запис не збігається з даними Spotify'))
        except (ValueError,RuntimeError) as exc:
            if not t.spotify or t.link or re.search(r'429|too many requests|sign in|not a bot|network is unreachable|disk full|no space left',str(exc),re.I):raise
            failure=exc
            continue
        folder=dest
        break
    else:
        raise failure
    if not url:
        if failure:raise failure
        raise ValueError(tr('No matching recording on YouTube','Не знайдено відповідної версії на YouTube'))
    from archive_import import AUDIO_SUFFIXES
    ext=str(data.get('ext') or '').lower()
    files=[p for p in folder.glob('source.*') if p.is_file() and p.stem=='source' and p.suffix.lower() in AUDIO_SUFFIXES|{'.mkv','.mov'}]
    src=next((p for p in files if p.suffix.lower()=='.'+ext),None)
    if not src and not ext and len(files)==1:src=files[0]
    if not src:raise ValueError(tr('No supported audio file received','Не отримано підтримуваного аудіофайлу'))
    meta=replace(t,title=t.title if t.spotify else data.get('track') or t.title,artist=t.artist if t.spotify else artist(data) or t.artist,album=t.album or data.get('album') or '',year=t.year or str(data.get('release_year') or data.get('upload_date') or '')[:4])
    emit(tr('Processing','Обробка'),.96,0,0)
    image=track_artwork(t,data,ctrl);cover=None
    if image:cover=folder/'cover.jpg';cover.write_bytes(image)
    ctrl.wait()
    result=convert(bin_dir,src,meta,n,fmt,ctrl,cover)
    if t.spotify and not t.page:t.page=url
    return result

def album_name(tracks):
    first=tracks[0]
    title=first.collection or first.album or (first.title if len(tracks)==1 else 'MusicCut')
    return stem('{title}',1,Track(title))[:65].rstrip(' .') or 'MusicCut'

def default_dest(tracks,target):
    base=storage.root()/'Downloads'
    title=album_name(tracks)
    return base/(title+'.zip' if target=='zip' else title)

def history_dir():
    return ROOT/'History'

def read_history():
    for file in history_dir().glob('*/queue.json'):
        try:
            if not re.fullmatch('[a-f0-9]{32}',file.parent.name):continue
            data=json.loads(file.read_text('utf8'))
            if not isinstance(data,dict) or not isinstance(data.get('tracks'),list) or not data['tracks']:continue
            if not isinstance(data['tracks'][0].get('title'),str):continue
            if not isinstance(data.get('results'),dict) or not isinstance(data.get('updated'),(int,float)):continue
            if data.get('fmt') not in FORMATS or data.get('target') not in ('timeline','folder','both','zip'):continue
            yield file.parent.name,data
        except (ValueError,OSError,AttributeError,TypeError):continue

def saved_paths(data):
    if data.get('archive') and Path(data['archive']).is_file():return [Path(data['archive'])]
    return [Path(v) for k,v in sorted(data['results'].items(),key=lambda kv:int(kv[0])) if Path(v).is_file()]

def lock_queue(directory):
    import msvcrt
    handle=(directory/'lock').open('a+b')
    try:
        handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:
        handle.close()
        raise RuntimeError(tr('This queue is already open.','Ця черга вже відкрита.'))
    return handle

class Batch:
    def __init__(self,tracks,bin_dir,fmt,target,dest,parallel,template,url="",uid=None):
        self.tracks=list(tracks);self.bin=bin_dir;self.fmt=fmt;self.target=target
        self.dest=Path(dest) if dest else default_dest(self.tracks,target)
        self.parallel=min(3,max(1,int(parallel)));self.ctrl=Control()
        self.results={};self.errors={};self.names={};self.zipfile=None
        self.template=template;self.url=url;self.created=time.time()
        self.uid=uid or uuid.uuid4().hex
        if not re.fullmatch('[a-f0-9]{32}',self.uid):raise ValueError('Invalid queue')
        self.directory=history_dir()/self.uid
        self.work=self.directory/'parts'
        self.handle=None
        used=set()
        for n,t in enumerate(self.tracks,1):
            base=stem(template,n,t);name=base;i=1
            while name.casefold() in used:
                i+=1;name=f'{base} ({i})'
            self.names[n]=name;used.add(name.casefold())
        self.directory.mkdir(parents=True,exist_ok=True)
        self.handle=lock_queue(self.directory)
        try:
            if uid:
                data=json.loads((self.directory/'queue.json').read_text('utf8'))
                self.created=data.get('created',data['updated'])
                if data.get('archive') and Path(data['archive']).is_file() and len(data['results'])==len(self.tracks):
                    try:
                        with zipfile.ZipFile(data['archive']) as archive:
                            if all(Path(v).name in archive.NameToInfo for v in data['results'].values()):
                                raise ValueError(tr('Archive already saved','Архів уже збережено'))
                    except zipfile.BadZipFile:pass
                for k,v in data['results'].items():
                    if Path(v).is_file():self.results[int(k)]=Path(v)
            self.save()
        except Exception:
            self.handle.close();raise
    @classmethod
    def resume(cls,uid,data,bin_dir):
        return cls([Track(**t) for t in data['tracks']],bin_dir,data['fmt'],data['target'],
                   data['dest'],data['parallel'],data['template'],data['url'],uid)
    def save(self):
        data=dict(tracks=[asdict(t) for t in self.tracks],results={k:str(p) for k,p in self.results.items()},
                  created=self.created,updated=time.time(),errors=self.errors,url=self.url,template=self.template,fmt=self.fmt,target=self.target,
                  dest=str(self.dest),parallel=self.parallel,archive=str(self.zipfile) if self.zipfile else '')
        tmp=self.directory/'queue.tmp'
        with tmp.open('w',encoding='utf8') as f:
            json.dump(data,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
        tmp.replace(self.directory/'queue.json')
    def run(self,emit):
        self.work.mkdir(exist_ok=True)
        def one(n,t):
            self.ctrl.wait()
            folder=self.work/str(n)
            result=download(self.bin,t,n,self.fmt,folder,self.ctrl,lambda *args:emit(n,*args))
            self.ctrl.wait()
            dest=self.work/'zip' if self.target=='zip' else self.dest
            path=publish(result,dest/(self.names[n]+result.suffix),self.ctrl)
            shutil.rmtree(folder,ignore_errors=True)
            return path
        self.errors.clear()
        with ThreadPoolExecutor(max_workers=self.parallel) as pool:
            tasks={pool.submit(one,n,t):n for n,t in enumerate(self.tracks,1) if n not in self.results}
            for future in as_completed(tasks):
                n=tasks[future]
                try:
                    self.results[n]=future.result()
                except Stop:pass
                except Exception as e:
                    self.errors[n]=str(e)[:500]
                    self.save()
                    emit(n,tr('Failed','Помилка'),0,0,0)
                else:
                    try:self.save()
                    except OSError:
                        self.ctrl.cancel();raise
                    emit(n,tr('Done','Готово'),1,0,0)
        self.ctrl.wait()
        if self.target=='zip' and self.results and not self.errors:self.archive()
    def archive(self):
        tmp=self.work/'mix.zip'
        with zipfile.ZipFile(tmp,'w',allowZip64=True) as z:
            for p in self.paths():
                with p.open('rb') as inp,z.open(p.name,'w',force_zip64=True) as out:
                    while data:=inp.read(1024**2):self.ctrl.wait();out.write(data)
        self.zipfile=publish(tmp,self.dest,self.ctrl)
        self.save()
    def paths(self):return [self.results[i] for i in sorted(self.results)]
    def cleanup(self,discard=False):
        self.ctrl.cancel()
        if not self.handle or self.handle.closed:return
        try:
            if len(self.results)==len(self.tracks) and (self.target!='zip' or self.zipfile):
                shutil.rmtree(self.work,ignore_errors=True)
            else:
                (self.work/'mix.zip').unlink(missing_ok=True)
        except OSError:pass
        finally:self.handle.close()
