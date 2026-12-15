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
    for name in ['musiccut.py','engine.py','ui.py','archive_import.py','zip_picker.py','windows_drop.py','README.md','test_engine.py','test_ui.py','test_zip_import.py','test_zip_ui.py','test_transport.py']:
        add(z,APP/name,'app/'+name)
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
    add(z,FF/'LICENSE','app/licenses/FFmpeg-LICENSE.txt');add(z,FF/'README.txt','app/licenses/FFmpeg-README.txt')
    z.writestr('app/licenses/NOTICE.txt','MusicCut bundles the existing FFmpeg 9.1 essentials build by gyan.dev and Python 3.12.10 for private local execution. See included licenses and original README. FFmpeg source: https://ffmpeg.org/download.html ; build information: https://www.gyan.dev/ffmpeg/builds/ ; Python source: https://www.python.org/downloads/source/ . Python Tcl/Tk license notices are retained in the runtime Tcl/Tk directories.\n')
with zipfile.ZipFile(PAYLOAD) as z:
    print(f'Payload entries: {len(z.infolist())}; uncompressed: {sum(p.file_size for p in z.infolist()):,} bytes',flush=True)
    assert z.testzip() is None
sha=hashlib.file_digest(PAYLOAD.open('rb'),'sha256').hexdigest()
(ROOT/'PayloadVersion.cs').write_text('internal static class PayloadVersion { internal const string Id = "1.5-'+sha[:16]+'"; }\n','utf-8')
ico=Image.new('RGBA',(256,256),(0,0,0,0));d=ImageDraw.Draw(ico);d.rounded_rectangle((8,8,248,248),radius=45,fill='#16756C');
for x,h in [(57,62),(92,127),(128,172),(164,110),(199,66)]:
    d.rounded_rectangle((x-9,128-h/2,x+9,128+h/2),radius=9,fill='#FFFFFF')
ico.save(ROOT/'MusicCut.ico',sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
print('Payload:',PAYLOAD.stat().st_size,'bytes, SHA256:',sha,flush=True)
