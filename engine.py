import re
import os, sys, json, shutil, subprocess, math, array
import preferences as prefs
from preferences import tr
from pathlib import Path
from dataclasses import dataclass, field

BASE=Path(__file__).resolve().parent
FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0)


def find_tools():
    paths=[BASE/'bin', BASE/'ffmpeg'/'bin']
    if os.getenv('FFMPEG_HOME'): paths.insert(0,Path(os.environ['FFMPEG_HOME']))
    try: paths.insert(0, Path(json.loads((BASE/'settings.json').read_text('utf-8'))['ffmpeg_dir']))
    except (OSError,ValueError,KeyError): pass
    found=shutil.which('ffmpeg')
    if found: paths.append(Path(found).parent)
    return next((p for p in paths if all((p/(n+'.exe')).is_file() for n in ('ffmpeg','ffprobe','ffplay'))),None)

def checked(cmd,ctrl=None):
    if ctrl is not None:
        return ctrl.run(cmd,timeout=3600,binary=True)
    p=subprocess.run([str(x) for x in cmd],creationflags=FLAGS,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if p.returncode: raise RuntimeError(p.stderr.decode('utf-8','replace').strip() or tr('FFmpeg error','Помилка FFmpeg'))
    return p.stdout

@dataclass
class Clip:
    path:str
    samples:int
    rate:int
    channels:int
    layout:str
    codec:str
    fmt:str
    bits:int
    start:int=0
    end:int=0
    peaks:list=field(default_factory=list)
    title:str=''
    source_url:str=''
    history_key:str=''
    artist:str=''
    album:str=''
    @property
    def name(self):return Path(self.path).name
    @property
    def duration(self):return self.samples/self.rate
    @property
    def length(self):return (self.end-self.start)/self.rate

def probe(bin_dir,path,ctrl=None,*,quick=False):
    d=json.loads(checked([bin_dir/'ffprobe.exe','-v','error','-select_streams','a:0','-show_entries',
                          'stream=sample_rate,channels,channel_layout,codec_name,sample_fmt,bits_per_raw_sample,bits_per_sample,duration:stream_tags=title,artist,album,album_artist:format=duration:format_tags=title,artist,album,album_artist',
                          '-of','json',path],ctrl))
    if not d.get('streams'): raise RuntimeError(tr('No audio stream found','У файлі немає аудіо'))
    s=d['streams'][0]; rate=int(s['sample_rate']); channels=int(s['channels'])
    def integer(v):
        try:return int(v)
        except (ValueError,TypeError):return 0
    samples=0
    if quick:
        # For listening, use the media header instead of decoding an entire album.
        # Editing and precision exports always use the exact sample count below.
        try:
            duration=float(s.get('duration') or d.get('format',{}).get('duration') or 0)
            if 0<duration<10**8:samples=round(duration*rate)
        except (TypeError,ValueError,OverflowError):pass
    if samples<=0:
        raw=checked([bin_dir/'ffprobe.exe','-v','error','-select_streams','a:0','-show_frames','-show_entries','frame=nb_samples','-of','csv=p=0',path],ctrl).decode('utf-8','replace')
        samples=sum(int(v) for line in raw.splitlines() if (v:=line.strip().split(',')[0]).isdigit())
    if samples<1:raise RuntimeError(tr('Could not count audio samples','Не вдалося визначити кількість аудіосемплів'))
    tags={k.casefold():v.strip() for part in (s,d.get('format',{})) for k,v in part.get('tags',{}).items()
          if isinstance(v,str) and v.strip()}
    return Clip(str(Path(path).resolve()),samples,rate,channels,s.get('channel_layout') or {1:'mono',2:'stereo'}.get(channels,f'{channels}c'),s.get('codec_name','?'),s.get('sample_fmt',''),integer(s.get('bits_per_raw_sample')) or integer(s.get('bits_per_sample')),0,samples,
                title=tags.get('title',''),artist=tags.get('artist') or tags.get('album_artist',''),album=tags.get('album',''))

def waveform(bin_dir,c,ctrl=None):
    raw=checked([bin_dir/'ffmpeg.exe','-v','error','-i',c.path,'-map','0:a:0','-ac','1','-ar','2000','-f','f32le','-'],ctrl)
    a=array.array('f');a.frombytes(raw[:len(raw)//4*4]);
    if sys.byteorder!='little':a.byteswap()
    step=max(1,math.ceil(len(a)/1800));return [min(1,max(abs(v) for v in a[i:i+step])) for i in range(0,len(a),step)]

def seconds(s):
    # Pasted timestamps may have spaces next to separators.
    s=re.sub(r'\s*([:.,])\s*',r'\1',s.strip()).replace(',','.')
    if not re.fullmatch(r'(?:[0-9]{1,6}:){0,2}(?:[0-9]{1,6}(?:\.[0-9]*)?|\.[0-9]+)',s):
        raise ValueError(tr('Enter a time such as 00:32.125 or 32.125 seconds.',
                            'Введи час у форматі 00:32.125 або 32,125 секунди.'))
    result=0
    for part in s.split(':'):
        result=result*60+float(part)
    return result

def trim_sample(text,clip,current,is_end=False):
    value=seconds(text)
    # Re-entering displayed milliseconds should preserve sub-ms sample precision.
    if value==seconds(tc(current/clip.rate,True)):
        return current
    if is_end and value>=seconds(tc(clip.duration,True)):
        return clip.samples
    return round(value*clip.rate)

def tc(t,precise=False):
    ms=round(max(0,t)*1000);m,s=divmod(ms//1000,60);h,m=divmod(m,60)
    return (f'{h}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}')+(f'.{ms%1000:03d}' if precise else '')

def compatible(cs):
    # A float64 cannot represent all possible signed 64-bit integer samples exactly.
    formats={c.fmt.rstrip('p') for c in cs}
    return len({(c.rate,c.channels,c.layout) for c in cs})==1 and not ('s64' in formats and bool(formats & {'flt','dbl'}))
def depth(c):return c.bits or {'u8':8,'s16':16,'s32':32,'s64':64}.get(c.fmt.rstrip('p'),32)
def pcm_codec(cs):
    fs={c.fmt.rstrip('p') for c in cs}
    if 'dbl' in fs:return 'pcm_f64le'
    if 'flt' in fs:return 'pcm_f64le' if any(depth(c)>24 and c.fmt.rstrip('p')!='flt' for c in cs) else 'pcm_f32le'
    b=max(map(depth,cs));return 'pcm_u8' if b<=8 else 'pcm_s16le' if b<=16 else 'pcm_s24le' if b<=24 else 'pcm_s32le' if b<=32 else 'pcm_s64le'

def flac_ok(cs):return compatible(cs) and all(c.fmt.rstrip('p') in ('u8','s16','s32') and depth(c)<=24 for c in cs)

def exact_command(bin_dir,cs,out,mode):
    if not compatible(cs):raise ValueError(tr('Sample rates or channels differ. Export separately to avoid resampling.','Несумісні частоти або канали. Експортуйте окремо, щоб уникнути ресемплінгу.'))
    if mode=='flac':
        if not flac_ok(cs):raise ValueError(tr('FLAC would require quantization. Use WAV.','FLAC потребував би квантування. Використайте WAV.'))
        samplefmt='s16' if max(map(depth,cs))<=16 else 's32'
    else:
        samplefmt={'pcm_u8':'u8','pcm_s16le':'s16','pcm_s24le':'s32','pcm_s32le':'s32','pcm_s64le':'s64','pcm_f32le':'flt','pcm_f64le':'dbl'}[pcm_codec(cs)]
    cmd=[bin_dir/'ffmpeg.exe','-v','error','-y'];chains=[]
    for i,c in enumerate(cs):
        cmd+=['-i',c.path];chains.append(f'[{i}:a:0]atrim=start_sample={c.start}:end_sample={c.end},asetpts=PTS-STARTPTS,aformat=sample_fmts={samplefmt}[a{i}]')
    if len(cs)>1:
        chains.append(''.join(f'[a{i}]' for i in range(len(cs)))+f'concat=n={len(cs)}:v=0:a=1[out]');label='[out]'
    else:label='[a0]'
    cmd+=['-filter_complex',';'.join(chains),'-map',label,'-map_metadata','-1','-map_chapters','-1']
    if mode=='flac':
        if not flac_ok(cs):raise ValueError(tr('FLAC would require quantization. Use WAV.','FLAC потребував би квантування. Використайте WAV.'))
        b=16 if max(map(depth,cs))<=16 else 24;cmd+=['-c:a','flac','-sample_fmt','s16' if b==16 else 's32','-bits_per_raw_sample',str(b)]
    else:cmd+=['-c:a',pcm_codec(cs),'-rf64','auto']
    return cmd+[out]

def copy_command(bin_dir,c,out):
    return [bin_dir/'ffmpeg.exe','-v','error','-y','-i',c.path,'-ss',f'{c.start/c.rate:.9f}','-t',f'{c.length:.9f}','-map','0:a:0','-map_metadata','0','-vn','-c:a','copy',out]

def mp3_ok(cs):
    return bool(cs) and compatible(cs) and all(c.codec=='mp3' for c in cs)

def restore_mp3_art(cs,out):
    """Keep a front cover on cuts and on mixes from a single tagged album."""
    try:
        from mutagen import MutagenError
        from mutagen.id3 import ID3,ID3NoHeaderError
    except ImportError:return
    try:
        first=ID3(cs[0].path)
        pictures=first.getall('APIC')
        if not pictures:return
        picture=next((p for p in pictures if p.type==3),next((p for p in pictures if p.type==0),None))
        if not picture or picture.mime not in ('image/png','image/jpeg') or len(picture.data)>8*1024**2:return
        keys=('TIT2','TPE1','TPE2','TALB','TDRC','TRCK','TPOS')
        if len(cs)>1:
            album=str(first.get('TALB','')).strip()
            artist=str(first.get('TPE2') or first.get('TPE1','')).strip()
            if not album or not artist:return
            for c in cs[1:]:
                other=ID3(c.path)
                if str(other.get('TALB','')).strip()!=album or str(other.get('TPE2') or other.get('TPE1','')).strip()!=artist:return
            keys=('TALB','TPE2') if 'TPE2' in first else ('TALB','TPE1')
    except (MutagenError,OSError,ValueError):
        return
    try:tags=ID3(out)
    except ID3NoHeaderError:tags=ID3()
    for key in keys:
        if key in first:tags.add(first[key])
    picture.type=3
    tags.delall('APIC')
    tags.add(picture)
    tags.update_to_v23()
    tags.save(out,v2_version=3)

def export_mp3(bin_dir,cs,out):
    import tempfile
    if not mp3_ok(cs):
        raise ValueError(tr('Use MP3 tracks with matching sample rates and channel counts.','Потрібні MP3 з однаковою частотою та кількістю каналів.'))
    with tempfile.TemporaryDirectory(dir=Path(out).parent) as folder:
        lines=['ffconcat version 1.0']
        for i,c in enumerate(cs):
            path=Path(c.path).resolve()
            if c.start or c.end!=c.samples or path.suffix.lower()!='.mp3':
                path=Path(folder)/f'{i}.mp3'
                checked(copy_command(bin_dir,c,path))
                if not checked([bin_dir/'ffprobe.exe','-v','error','-select_streams','a:0','-show_entries','packet=size','-of','csv=p=0',path]).strip():
                    raise ValueError(tr('Too short for MP3. Try WAV.','Фрагмент надто короткий для MP3. Спробуйте WAV.'))
            name=path.as_posix()
            if any(x in name for x in '\r\n'): raise ValueError(tr('Invalid path','Некоректний шлях'))
            lines.append("file '"+name.replace("'","'\\''")+"'")
        manifest=Path(folder)/'tracks.ffconcat'
        manifest.write_text('\n'.join(lines)+'\n',encoding='utf8')
        checked([bin_dir/'ffmpeg.exe','-v','error','-xerror','-y','-f','concat','-safe','0','-i',manifest,
                 '-map','0:a:0','-map_metadata','-1','-c:a','copy','-f','mp3',out])
        restore_mp3_art(cs,out)
        result=probe(bin_dir,out)
        if result.codec!='mp3' or result.rate!=cs[0].rate or result.channels!=cs[0].channels or abs(result.duration-sum(c.length for c in cs))>len(cs)*5*1152/result.rate:
            raise ValueError(tr('Could not verify MP3 duration. Try WAV.','Не вдалося перевірити тривалість MP3. Спробуйте WAV.'))
