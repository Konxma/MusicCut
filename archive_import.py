"""Safe, lossless audio-only ZIP import and numeric ordering."""
from __future__ import annotations
import preferences as prefs
from preferences import tr

import hashlib
import os
import re
import shutil
import stat
import tempfile
import uuid
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

AUDIO_SUFFIXES={'.mp3','.wav','.flac','.m4a','.aac','.ogg','.opus','.wma','.aiff','.aif','.alac','.mka','.webm','.mp4','.ape','.wv','.mp2','.ac3','.dts','.aifc','.caf','.amr'}
MAX_AUDIO_FILES=1200
MAX_AUDIO_BYTES=16*1024**3
MAX_TRACK_BYTES=4*1024**3


@dataclass(frozen=True)
class ImportTrack:
    path:str
    entry_index:int|None
    member:str
    size:int
    crc:int=0

    @property
    def name(self):
        return self.member.replace('\\','/').rsplit('/',1)[-1] if self.entry_index is not None else Path(self.path).name

    @property
    def number(self):
        # Use the first numeric token of the filename; ignore directories and extension.
        m=re.search(r'\d+',Path(self.name).stem)
        return int(m.group()) if m and len(m.group())<=18 else None

    @property
    def source(self):
        return Path(self.path).name if self.entry_index is not None else tr('Standalone file','Окремий файл')


def natural_key(name):
    return tuple((1,len(p.lstrip('0')),p.lstrip('0')) if p.isdigit() else (0,p.casefold()) for p in re.split(r'(\d+)',name))


def numeric_order(items,descending=False):
    return sorted(items,key=lambda item:(item.number is None,(-item.number if descending else item.number) if item.number is not None else 0,natural_key(item.name)))


def scan_inputs(paths):
    """Inspect ZIP central directories only. No audio data is extracted until confirmed."""
    tracks=[];warnings=[]
    for raw in paths:
        p=Path(raw).resolve()
        if p.suffix.lower()!='.zip':
            if p.is_file():tracks.append(ImportTrack(str(p),None,p.name,p.stat().st_size))
            else:warnings.append(tr(f'{p.name}: file not found',f'{p.name}: файл не знайдено'))
            continue
        try:
            with zipfile.ZipFile(p) as z:
                audio=[];size=0
                for i,info in enumerate(z.infolist()):
                    if info.is_dir():continue
                    member=info.filename.replace('\\','/')
                    if Path(member).suffix.lower() not in AUDIO_SUFFIXES or '__MACOSX' in member.split('/') or member.rsplit('/',1)[-1].startswith('._'):continue
                    if stat.S_ISLNK(info.external_attr>>16):warnings.append(tr(f'{p.name}: skipped link {member}',f'{p.name}: пропущено посилання {member}'));continue
                    if info.flag_bits&1:warnings.append(tr(f'{p.name}: password required for {member}',f'{p.name}: пароль захищає {member}'));continue
                    if info.file_size>MAX_TRACK_BYTES:raise ValueError(tr('A track exceeds 4 GiB','Один із треків перевищує 4 ГіБ'))
                    size+=info.file_size
                    if size>MAX_AUDIO_BYTES:raise ValueError(tr('Audio in this archive exceeds 16 GiB','Аудіофайли в архіві перевищують 16 ГіБ'))
                    audio.append(ImportTrack(str(p),i,info.filename,info.file_size,info.CRC))
                    if len(audio)>MAX_AUDIO_FILES:raise ValueError(tr('A ZIP can contain up to 1200 tracks','В одному ZIP дозволено до 1200 треків'))
                if audio:tracks.extend(audio)
                else:warnings.append(tr(f'{p.name}: no audio files found',f'{p.name}: аудіофайлів не знайдено'))
        except (OSError,ValueError,zipfile.BadZipFile,NotImplementedError) as exc:
            warnings.append(f'{p.name}: {exc}')
    return tracks,warnings


def cache_root():
    override=os.environ.get('MUSICCUT_IMPORT_CACHE')
    import storage
    return Path(override) if override else storage.root()/'ImportedAudio'


def safe_name(name):
    # We never recreate paths from ZIP entries: each track gets its own numbered folder.
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',name).strip(' .') or 'track'
    stem,suffix=os.path.splitext(name)
    if re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])',stem):stem='_'+stem
    return (stem[:145] or 'track')+suffix[:15]


def cached_path(dest,item):
    return dest/f'{item.entry_index:05d}'/safe_name(item.name)


def valid_cache(dest,items):
    if not (dest/'.complete').is_file():return False
    try:
        for item in items:
            p=cached_path(dest,item)
            if not p.is_file() or p.stat().st_size!=item.size:return False
            crc=0
            with p.open('rb') as f:
                for block in iter(lambda:f.read(1024*1024),b''):crc=zlib.crc32(block,crc)
            if crc&0xffffffff!=item.crc:return False
    except OSError:return False
    return True


def unpack_archive(items,root):
    archive=Path(items[0].path);root.mkdir(parents=True,exist_ok=True)
    with archive.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
    dest=root/digest
    # Keep old extracted tracks available to previously saved projects, even if damaged.
    if valid_cache(dest,items):return {i:str(cached_path(dest,i)) for i in items}
    if dest.exists():dest=root/(digest+'-'+uuid.uuid4().hex[:8])
    stage=Path(tempfile.mkdtemp(prefix='.unpack-',dir=root))
    try:
        with zipfile.ZipFile(archive) as z:
            listing=z.infolist()
            for item in items:
                if item.entry_index>=len(listing):raise ValueError(tr('ZIP changed after preview','ZIP змінився після попереднього перегляду'))
                info=listing[item.entry_index]
                if (info.filename,info.file_size,info.CRC)!=(item.member,item.size,item.crc):raise ValueError(tr('ZIP changed after preview','ZIP змінився після попереднього перегляду'))
                p=cached_path(stage,item);p.parent.mkdir(parents=True,exist_ok=True);size=0;crc=0
                with z.open(info,'r') as src,p.open('xb') as out:
                    for block in iter(lambda:src.read(1024*1024),b''):
                        size+=len(block)
                        if size>item.size or size>MAX_TRACK_BYTES:raise ValueError(tr('Extracted track size does not match the archive','Розмір розпакованого треку не відповідає опису'))
                        crc=zlib.crc32(block,crc);out.write(block)
                if size!=item.size or crc&0xffffffff!=item.crc:raise ValueError(tr(f'Corrupted track: {item.name}',f'Пошкоджений трек: {item.name}'))
        (stage/'.complete').write_text(digest,'ascii')
        try:stage.rename(dest)
        except OSError:
            if valid_cache(dest,items):return {i:str(cached_path(dest,i)) for i in items}
            raise
        return {i:str(cached_path(dest,i)) for i in items}
    finally:
        if stage.exists():shutil.rmtree(stage,ignore_errors=True)


def materialize_ordered(items,root=None):
    """Return original/extracted paths in the exact user-confirmed ordering."""
    root=Path(root) if root is not None else cache_root();groups={};resolved={};errors=[]
    for item in items:
        if item.entry_index is None:resolved[item]=item.path
        else:groups.setdefault(item.path,[]).append(item)
    for path,group in groups.items():
        try:resolved.update(unpack_archive(list(dict.fromkeys(group)),root))
        except (OSError,ValueError,RuntimeError,zipfile.BadZipFile,NotImplementedError) as exc:errors.append(f'{Path(path).name}: {exc}')
    return [resolved[i] for i in items if i in resolved],errors
