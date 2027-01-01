"""Build an offline, self-contained payload from the validated local MusicCut release."""
from pathlib import Path
import os, sys, zipfile, hashlib, json
from PIL import Image, ImageDraw

ROOT=Path(__file__).resolve().parent
APP=ROOT
PY=Path(sys.executable).resolve().parent
FF=Path(os.environ['FFMPEG_HOME']).resolve().parent
PAYLOAD=ROOT/'payload.zip'

def add(z,p,dst):
    if not p.is_file():raise FileNotFoundError(p)
    z.write(p,dst)

def tree(z,base,dst,skip=()):
    for p in sorted(base.rglob('*')):
        if not p.is_file():continue
        rel=p.relative_to(base)
        if any(part in skip for part in rel.parts) or p.suffix.lower() in ('.pyc','.pyo','.lib','.a','.obj'):continue
        add(z,p,dst+'/'+rel.as_posix())

with zipfile.ZipFile(PAYLOAD,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
    for name in ['playback.py','storage.py','download_history.py','link_engine.py','link_dialog.py','link.svg','link-light.png','link-dark.png','test_links.py','musiccut.py','preferences.py','engine.py','ui.py','archive_import.py','zip_picker.py','windows_drop.py','README.md','test_engine.py','test_ui.py','test_zip_import.py','test_zip_ui.py','test_transport.py']:
        add(z,APP/name,'app/'+name)
    add(z,APP/'sources.py','app/sources.py')
    for name in ('player.py','player_view.py','player_art.py','player_library.py','player.svg','player-dark.png','player-light.png','test_player.py','test_player_files.py'):
        add(z,APP/name,'app/'+name)
    deps=Path(os.environ.get('MUSICCUT_DEPS',ROOT.parent.parent/'work/deps'))
    assert hashlib.file_digest((deps/'yt-dlp.exe').open('rb'),'sha256').hexdigest()=='4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6'
    add(z,deps/'yt-dlp.exe','app/bin/yt-dlp.exe')
    add(z,Path(os.environ.get('MUSICCUT_NODE','C:/Program Files/nodejs/node.exe')),'app/bin/node.exe')
    for name in ['node-LICENSE.txt','yt-LICENSE.txt']:add(z,deps/name,'app/licenses/'+name)
    for lib,name in [(deps,'mutagen'),(PY/'Lib/site-packages','PIL')]:
        tree(z,lib/name,'runtime/Lib/site-packages/'+name,('__pycache__',))
        package='pillow' if name=='PIL' else name
        info=next(lib.glob(package+'-*.dist-info'))
        tree(z,info,'runtime/Lib/site-packages/'+info.name)
    print('Packing Python and Tcl/Tk...',flush=True)
    for name in ['python.exe','pythonw.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt']:
        add(z,PY/name,'runtime/'+name)
    tree(z,PY/'Lib','runtime/Lib',('__pycache__','site-packages','test','ensurepip','idlelib','turtledemo','venv'))
    for p in (PY/'DLLs').iterdir():
        if p.is_file() and p.suffix in ('.pyd','.dll') and not p.name.startswith(('_test','_ctypes_test')):add(z,p,'runtime/DLLs/'+p.name)
    for name in ['tcl8','tcl8.6','tk8.6']:
        tree(z,PY/'tcl'/name,'runtime/tcl/'+name,('__pycache__',))
    for name in ['ffmpeg.exe','ffprobe.exe','ffplay.exe']:
        print('Packing '+name+'...',flush=True);add(z,FF/'bin'/name,'app/bin/'+name)
    for src,dest in [('LICENSE','FFmpeg-LICENSE.txt'),('README.txt','FFmpeg-README.txt')]:
        add(z,FF/src if (FF/src).is_file() else FF/'licenses'/dest,'app/licenses/'+dest)
    z.writestr('app/licenses/NOTICE.txt','MusicCut bundles the existing FFmpeg 9.1 essentials build by gyan.dev and Python 3.12.10 for private local execution. See included licenses and original README. FFmpeg source: https://ffmpeg.org/download.html ; build information: https://www.gyan.dev/ffmpeg/builds/ ; Python source: https://www.python.org/downloads/source/ . Python Tcl/Tk license notices are retained in the runtime Tcl/Tk directories.\n')
with zipfile.ZipFile(PAYLOAD) as z:
    print(f'Payload entries: {len(z.infolist())}; uncompressed: {sum(p.file_size for p in z.infolist()):,} bytes',flush=True)
    assert z.testzip() is None
sha=hashlib.file_digest(PAYLOAD.open('rb'),'sha256').hexdigest()
(ROOT/'PayloadVersion.cs').write_text('internal static class PayloadVersion { internal const string Id = "1.10.1-'+sha[:16]+'"; }\n','utf-8')
ico=Image.new('RGBA',(256,256),(0,0,0,0));d=ImageDraw.Draw(ico);d.rounded_rectangle((8,8,248,248),radius=45,fill='#16756C');
for x,h in [(57,62),(92,127),(128,172),(164,110),(199,66)]:
    d.rounded_rectangle((x-9,128-h/2,x+9,128+h/2),radius=9,fill='#FFFFFF')
ico.save(ROOT/'MusicCut.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
print('Payload:',PAYLOAD.stat().st_size,'bytes, SHA256:',sha,flush=True)
