from pathlib import Path
import os,json
path=Path(os.environ.get('MUSICCUT_PREFS', Path(os.environ.get('LOCALAPPDATA',Path.home()))/'MusicCut'/'appearance.json'))
DEFAULT_FADE=8
MAX_FADE=500
def load():
    global language,theme,fade_ms
    try:
        data=json.loads(path.read_text('utf8'))
        if not isinstance(data,dict):data={}
    except (ValueError,OSError):data={}
    ms=data.get('fade_ms')
    fade_ms=ms if type(ms) is int and 0<=ms<=MAX_FADE else DEFAULT_FADE
    language='en' if data.get('language')=='en' else 'uk'
    theme='dark' if data.get('theme')=='dark' else 'light'
def save():
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp=path.with_suffix('.'+str(os.getpid())+'.tmp')
    tmp.write_text(json.dumps(dict(language=language,theme=theme,fade_ms=fade_ms)),'utf8')
    tmp.replace(path)
def tr(en,uk):return uk if language=='uk' else en
load()
