"""Bounded artwork handling and atomic, audio-preserving player exports."""
import base64
from dataclasses import replace
import hashlib
import io
import os
from pathlib import Path
import tempfile
import json

from PIL import Image, ImageOps, UnidentifiedImageError
import mutagen
from mutagen.flac import Picture

import preferences as prefs
from preferences import tr
from engine import copy_command, exact_command, probe
from link_engine import embed_cover

IMAGES={'.jpg','.jpeg','.png','.webp'}
NATIVE={'.mp3','.wav','.flac','.m4a','.mp4','.alac','.ogg','.opus','.aiff','.aif','.aifc'}
MAX_BYTES=24*1024**2
MAX_PIXELS=32_000_000


def cover_path(path):
    # Opening two files with identical names in different albums must not mix covers.
    p=Path(path)
    stat=p.stat()
    key=f'{os.path.normcase(str(p))}|{stat.st_size}|{stat.st_mtime_ns}'
    return prefs.path.parent/'Covers'/(hashlib.sha256(key.encode('utf8')).hexdigest()+'.jpg')


def embedded(path):
    audio=mutagen.File(path)
    tags=getattr(audio,'tags',None) or {}
    pictures=getattr(audio,'pictures',[]) or (tags.getall('APIC') if hasattr(tags,'getall') else [])
    if pictures:
        return next((p for p in pictures if p.type==3),pictures[0]).data
    if tags.get('covr'):
        return bytes(tags['covr'][0])
    if tags.get('metadata_block_picture'):
        for value in tags['metadata_block_picture']:
            if len(value)>MAX_BYTES*4//3+1024:continue
            picture=Picture(base64.b64decode(value))
            if picture.type==3:return picture.data
    return None


def bounded_read(path):
    with path.open('rb') as stream:
        data=stream.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES:raise ValueError(tr('Choose a picture under 24 MB.', 'Вибери зображення до 24 МБ.'))
    return data


def decode(data,size):
    try:
        if not data or len(data)>MAX_BYTES:raise ValueError
        with Image.open(io.BytesIO(data),formats=['PNG','JPEG','WEBP']) as im:
            if im.width*im.height>MAX_PIXELS or max(im.size)>16384:
                raise ValueError(tr('Picture too large. Limit: 32 megapixels.', 'Завелике зображення. Межа — 32 мегапікселі.'))
            im.draft('RGB',(size,size))
            im.thumbnail((size,size),Image.Resampling.LANCZOS)
            image=ImageOps.exif_transpose(im)
            if image.has_transparency_data:
                canvas=Image.new('RGB',image.size,'white')
                canvas.paste(image,mask=image.convert('RGBA').getchannel('A'))
                return canvas
            return image.convert('RGB')
    except (Image.DecompressionBombError,OSError,UnidentifiedImageError,SyntaxError):
        raise ValueError(tr('Choose a valid JPG, PNG or WebP.', 'Вибери справний JPG, PNG або WebP.')) from None


def jpeg(data):
    image=decode(data,1600)
    buf=io.BytesIO()
    image.save(buf,format='JPEG',quality=94,subsampling=0)
    return buf.getvalue()


def original_or_custom(path):
    custom=cover_path(path)
    return (bounded_read(custom),True) if custom.is_file() else (embedded(path),False)


def preview(path):
    data,custom=original_or_custom(path)
    if not data:return None,False
    return ImageOps.pad(decode(data,112),(112,112),method=Image.Resampling.LANCZOS,color='#222629'),custom


def change(path,source,ctrl):
    target=cover_path(path)
    ctrl.check()
    if source is None:
        target.unlink(missing_ok=True)
        return
    data=jpeg(bounded_read(Path(source)))
    target.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False,suffix='.tmp') as temp:
        tmp=Path(temp.name)
        try:
            temp.write(data)
            temp.close()
            ctrl.check()
            tmp.replace(target)
        finally:
            temp.close()
            tmp.unlink(missing_ok=True)


def extension(c):
    suffix=Path(c.path).suffix.lower()
    if suffix in NATIVE:return suffix
    # Keep the compressed audio packets when the original container cannot carry a cover.
    return {'opus':'.opus','vorbis':'.ogg','mp3':'.mp3','flac':'.flac',
            'aac':'.m4a','alac':'.m4a'}.get(c.codec,'.mka')


def copy_bytes(src,dst,ctrl):
    with src.open('rb') as src_file, dst.open('xb') as dst_file:
        while block:=src_file.read(1024**2):
            ctrl.check()
            dst_file.write(block)


def preserve_cover(clips,out):
    """Respect a player override on editor exports of a single song."""
    if len(clips)!=1 or out.suffix.lower() not in NATIVE:return
    art=cover_path(clips[0].path)
    if art.is_file():embed_cover(out,art)


def save_copy(folder,c,dest,ctrl,*,picture=False):
    dest=Path(dest)
    source=Path(c.path)
    suffix='.jpg' if picture else extension(c)
    if dest.suffix.lower()!=suffix:
        raise ValueError(tr('Expected file extension ', 'Потрібне розширення ')+suffix)
    if dest.exists() or dest.resolve()==source.resolve():
        raise FileExistsError(tr('Choose a new file name.','Вибери нову назву файлу.'))
    ctrl.check()
    data,custom=original_or_custom(source)
    if not data:raise ValueError(tr('Choose a cover first.','Спершу вибери обкладинку.'))
    with tempfile.TemporaryDirectory(prefix='.musiccut-art-',dir=dest.parent) as work:
        cover=Path(work)/'cover.jpg'
        cover.write_bytes(data if custom else jpeg(data))
        out=cover if picture else Path(work)/('song'+suffix)
        if not picture:
            cut=bool(c.start or c.end!=c.samples)
            if not cut and source.suffix.lower()==suffix and suffix in NATIVE:
                copy_bytes(source,out,ctrl)
            elif cut and suffix in ('.wav','.flac'):
                # The persisted queue only stores the bounds, not the complete PCM format.
                original=probe(folder,source,ctrl)
                clip=replace(original,start=c.start,end=c.end)
                ctrl.run(exact_command(folder,[clip],out,suffix[1:]),timeout=3600)
            else:
                if cut:args=copy_command(folder,c,out)[:-1]
                else:args=[folder/'ffmpeg.exe','-nostdin','-v','error','-i',source,
                           '-map','0:a:0','-map_metadata','0','-c:a','copy']
                if suffix=='.mka':
                    args+=['-attach',cover,'-metadata:s:t','mimetype=image/jpeg',
                           '-metadata:s:t','filename=cover.jpg']
                ctrl.run(args+[out],timeout=3600)
            ctrl.check()
            if suffix!='.mka':
                embed_cover(out,cover)
                if embedded(out)!=cover.read_bytes():
                    raise ValueError(tr('Could not verify the cover.', 'Не вдалося перевірити обкладинку.'))
            streams=json.loads(ctrl.run([folder/'ffprobe.exe','-v','error','-show_entries',
                            'stream=codec_type,codec_name:stream_tags=filename','-of','json',out]))['streams']
            if not any(s.get('codec_type')=='audio' and s.get('codec_name')==c.codec for s in streams):
                raise ValueError(tr('Could not verify the audio.', 'Не вдалося перевірити аудіо.'))
            if suffix=='.mka' and not any(s.get('tags',{}).get('filename')=='cover.jpg' for s in streams):
                raise ValueError(tr('Could not verify the cover.', 'Не вдалося перевірити обкладинку.'))
        ctrl.check()
        if os.name=='nt':out.rename(dest)
        else:os.link(out,dest)
    return dest
