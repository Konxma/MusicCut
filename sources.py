"""Public media links. Only provider download formats are eligible for these imports."""
import re
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from preferences import tr

SC = 'soundcloud'
TT = 'tiktok'
DIRECT = (SC, TT)
SHORT = ('sc-short', 'tt-short')
HOSTS = {
    SC: ('soundcloud.com', 'www.soundcloud.com', 'm.soundcloud.com'),
    TT: ('tiktok.com', 'www.tiktok.com', 'm.tiktok.com'),
}
ART_HOSTS = ('sndcdn.com', 'tiktokcdn.com', 'tiktokcdn-us.com', 'tiktokcdn-eu.com',
             'tiktokcdn-eu.net', 'tiktokcdn-us.net', 'tiktokv.com', 'tiktokv.us')


def provider_link(u):
    host, path = u.hostname, u.path.rstrip('/')
    if u.scheme not in ('http','https') or u.netloc.lower()!=host or not path:
        return None
    if host in HOSTS[SC]:
        match = re.fullmatch(r'/([\w-]+)/(?:(sets)/)?([\w-]+)', path, re.ASCII)
        if match and match[1].lower() not in ('stations','discover','search','you','stream','charts','tags') and (
                match[2] or match[3].lower() not in ('tracks','albums','sets','likes','spotlight','comments','reposts')):
            return ('sc-set' if match[2] else SC), 'https://soundcloud.com'+path
    if host in ('on.soundcloud.com','soundcloud.app.goo.gl') and re.fullmatch(r'/[\w-]{4,120}',path,re.ASCII):
        return 'sc-short', 'https://'+host+path
    if host in HOSTS[TT]:
        if re.fullmatch(r'/(?:@[\w.-]{1,80}|share)/video/\d{5,24}',path,re.ASCII):
            return TT, 'https://www.tiktok.com'+path
        if re.fullmatch(r'/t/[\w-]{4,80}',path,re.ASCII):
            return 'tt-short', 'https://www.tiktok.com'+path+'/'
    if host in ('vm.tiktok.com','vt.tiktok.com') and re.fullmatch(r'/[\w-]{4,80}',path,re.ASCII):
        return 'tt-short', 'https://'+host+path+'/'
    return None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def redirect_location(url):
    # Never pass a short URL to a generic extractor. Inspect the next hop first.
    client = build_opener(NoRedirect)
    for method in ('HEAD','GET'):
        try:
            with client.open(Request(url,method=method,headers={'User-Agent':'MusicCut/1.9'}),timeout=7):
                pass
        except HTTPError as exc:
            with exc:
                if exc.code in (301,302,303,307,308):
                    return exc.headers.get('Location','')
                if method=='GET' or exc.code not in (403,405):
                    raise
    return ''


def expand(kind, url, ctrl):
    allowed = ('sc-short',SC,'sc-set') if kind=='sc-short' else ('tt-short',TT)
    seen=set()
    for _ in range(4):
        ctrl.check()
        if url in seen:break
        seen.add(url)
        location=redirect_location(url)
        ctrl.check()
        if not location or len(location)>4096 or re.search(r'[\s\\\x00-\x1f]',location):break
        next_url=urlsplit(urljoin(url,location))
        pair=provider_link(next_url)
        if not pair or next_url.scheme!='https' or pair[0] not in allowed:break
        kind,url=pair
        if kind not in SHORT:return kind,url
    raise ValueError(tr('Paste the full link to the track or video.','Встав повне посилання на трек або відео.'))


def extractors(kind):
    return ['--use-extractors','TikTok' if kind==TT else 'soundcloud,soundcloud:set']


def eligible(kind,fmt):
    code=str(fmt.get('format_id') or '')
    if not re.fullmatch(r'download(?:[-_]\d+)?' if kind==SC else r'download(?:_addr)?(?:[-_]\d+)?',code):
        return False
    return not fmt.get('has_drm') and fmt.get('acodec')!='none'


def unavailable(kind):
    name='SoundCloud' if kind==SC else 'TikTok'
    return tr(f'{name} offers no public download for this item. If you own a copy, add it from disk.',
              f'{name} не надає відкритого завантаження. Якщо маєш файл, додай його з диска.')


def check_item(kind,item,ref):
    if item.get('is_live') or item.get('live_status') in ('is_live','is_upcoming') or item.get('has_drm'):
        return False
    if item.get('availability') not in (None,'public','unlisted'):
        return False
    item_id=str(item.get('id') or '')
    if not re.fullmatch('[0-9]{1,24}',item_id):
        return False
    if kind==TT and item_id!=ref.rsplit('/',1)[-1]:
        return False
    extractor=(item.get('extractor_key') or item.get('extractor') or '').casefold()
    if extractor!=kind:return False
    return True


def selector(kind):
    # A streaming URL or a TikTok soundtrack is not the creator's download.
    # Extract the audio of the allowed post, not a potentially different full song.
    if kind==SC:return 'bestaudio[format_id~="^download([-_][0-9]+)?$"]'
    return 'best*[format_id~="^download(_addr)?([-_][0-9]+)?$"][acodec!=?none]'
