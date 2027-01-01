"""Read-only index of local MusicCut downloads and a separate, explicit recycle action."""
from dataclasses import dataclass
from pathlib import Path
import math
import os

from archive_import import AUDIO_SUFFIXES, ImportTrack, natural_key
from download_history import inspect_record
import link_engine as net
import storage
from preferences import tr


@dataclass(frozen=True)
class Download:
    item: Path | ImportTrack
    title: str
    artist: str = ''
    album: str = ''
    duration: float = 0
    url: str = ''

    @property
    def key(self):
        if isinstance(self.item, Path):
            return self.item, None
        return Path(self.item.path), self.item.entry_index

    def metadata(self):
        return dict(title=self.title, artist=self.artist, album=self.album, url=self.url)


def local_audio(path):
    return (path.is_absolute() and not path.drive.startswith('\\') and
            path.suffix.lower() in AUDIO_SUFFIXES and path.is_file() and
            not path.is_symlink())


def downloads(cancelled):
    """Older jobs can point outside the current download folder, or into a ZIP."""
    found = {}
    for _, data in sorted(net.read_history(), key=lambda row: row[1]['updated'], reverse=True):
        if cancelled.is_set():
            return []
        try:
            _, files = inspect_record(data)
        except (OSError, TypeError, ValueError, KeyError, AttributeError):
            continue
        for n, (item, _) in sorted(files.items()):
            try:
                if not 1 <= n <= len(data['tracks']):
                    continue
                if isinstance(item, Path) and not local_audio(item):
                    continue
                info = data['tracks'][n-1]
                seconds = float(info.get('duration') or 0)
                entry = Download(item, str(info.get('title') or Path(item.name).stem),
                                 str(info.get('artist') or ''), str(info.get('album') or info.get('collection') or ''),
                                 seconds if math.isfinite(seconds) and 0 < seconds < 1e8 else 0,
                                 net.track_url(info, data.get('url')))
                found.setdefault(entry.key, entry)
            except (ValueError, TypeError, OSError, AttributeError, OverflowError):
                continue
    # Include legacy downloads and audio whose history was cleared. Do not walk
    # unrelated directories, network shares, junctions, or an entire music drive.
    for folder in dict.fromkeys((storage.root()/'Downloads', net.ROOT/'Downloads')):
        if not folder.is_absolute() or folder.drive.startswith('\\') or folder.is_symlink() or folder.is_junction():
            continue
        for base, dirs, names in os.walk(folder):
            if cancelled.is_set():
                return []
            base = Path(base)
            dirs[:] = sorted((name for name in dirs if not name.startswith('.') and
                              not (base/name).is_junction() and not (base/name).is_symlink()), key=natural_key)
            for name in sorted(names, key=natural_key):
                path = base/name
                if (path, None) in found or name.startswith('.'):
                    continue
                try:
                    if local_audio(path):
                        found[path, None] = Download(path, path.stem, album=base.name if base != folder else '')
                except OSError:
                    continue
    return list(found.values())


def recycle(path):
    """Recycle one explicitly confirmed local file. Never fall back to unlink."""
    import ctypes as ct
    import uuid
    if os.name != 'nt' or not local_audio(path):
        raise OSError(tr('File is unavailable.', 'Файл недоступний.'))
    pointer = ct.c_void_p
    uint = ct.c_uint
    def guid(s):
        return ct.create_string_buffer(uuid.UUID(s).bytes_le)
    def check(hr):
        if hr < 0:
            raise ct.WinError(hr)
    def invoke(obj, slot, *types):
        table = ct.cast(obj, ct.POINTER(ct.POINTER(pointer))).contents
        return ct.WINFUNCTYPE(ct.c_long, pointer, *types)(table[slot])
    shell = ct.WinDLL('shell32')
    ole = ct.WinDLL('ole32')
    # Dedicated STA worker. IFileOperation is available on supported Windows versions.
    check(ole.CoInitializeEx(None, 2))
    op, item = pointer(), pointer()
    try:
        check(ole.CoCreateInstance(guid('3ad05575-8857-4850-9277-11b85bdb8e09'), None, 1,
                                   guid('947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8'), ct.byref(op)))
        check(shell.SHCreateItemFromParsingName(ct.c_wchar_p(str(path)), None,
                                                guid('43826d1e-e718-42ee-bc55-a1e261c37bfe'), ct.byref(item)))
        # FOFX_RECYCLEONDELETE | FOFX_ADDUNDORECORD | FOF_WANTNUKEWARNING |
        # FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT. No permanent retry.
        check(invoke(op, 5, uint)(op, 0x80000 | 0x20000000 | 0x4000 | 0x40 | 0x10 | 4))
        check(invoke(op, 18, pointer, pointer)(op, item, None))  # DeleteItem
        check(invoke(op, 21)(op))  # PerformOperations
        aborted = ct.c_int()
        check(invoke(op, 22, pointer)(op, ct.byref(aborted)))
        if aborted.value or path.exists():
            raise OSError(tr('Could not move to the Recycle Bin.', 'Не вдалося перемістити до Кошика.'))
    finally:
        for obj in (item, op):
            if obj.value:
                invoke(obj, 2)(obj)
        ole.CoUninitialize()
