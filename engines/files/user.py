"""The user's own files: find, copy, move, rename, zip, open, recycle and undo. Names are matched here and never leave this PC.

Nothing is ever overwritten, and deleting means the Recycle Bin."""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
from difflib import SequenceMatcher
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import time
import uuid
import zipfile

from engines.files import FileError
from engines.planner.language import TOKEN, bones

KNOWN = {"desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "downloads": "374DE290-123F-4565-9164-39C4925E467B",
         "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
         "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "music": "4BD8D571-6D19-48D3-BE97-422220080E43"}
SAME = {"download": "downloads", "document": "documents", "picture": "pictures", "photos": "pictures", "images": "pictures",
        "video": "videos", "movies": "videos", "films": "videos", "songs": "music", "my documents": "documents"}
# "Downloads/*photos": all of a kind, whatever the ending.
PHOTOS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif", ".bmp", ".tif", ".tiff", ".avif", ".jfif"}
VIDEOS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".m4v", ".mpg", ".mpeg", ".3gp", ".ts"}
SONGS = {".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus", ".wma"}
PAPERS = {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp", ".md"}
KINDS = {name: ends for names, ends in (("photo photos image images picture pictures", PHOTOS), ("video videos movie movies film films", VIDEOS),
                                        ("song songs music audio", SONGS), ("document documents doc docs", PAPERS)) for name in names.split()}
GENERAL = {*KINDS, "file", "folder", "download", "new", "desktop", "फाइल", "फोटो", "वीडियो"}      # words that alone name no file
SPOKEN_ENDS = {"png": "पीएनजी|पी एन जी", "jpg": "जेपीजी|जेपेग|जे पी जी|jpeg", "mp4": "एमपी ?(4|फोर)|mp 4", "mp3": "एमपी ?(3|थ्री)|mp 3"}
# Opening one of these can run a program, so it always needs the user.
PROGRAMS = set(".exe .msi .msix .appx .msixbundle .appxbundle .appinstaller .bat .cmd .com .scr .pif .ps1 .psm1 .vbs .vbe .js .jse .wsf .wsh "
               ".hta .reg .lnk .url .cpl .msc .jar .py .pyw .sh .iso .img .vhd .vhdx .chm .inf .application .gadget .settingcontent-ms "
               ".library-ms .search-ms .xll .xlam .docm .xlsm .pptm .dll .sys".split())
PARTIAL = {".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp"}
FILE_STEPS = ("copy_file", "move_file", "rename_file", "delete_file", "new_folder", "open_file", "show_file", "zip_file", "unzip_file")
MOST, DEPTH, LOOKED_AT, SECONDS = 500, 5, 40000, 4.0
BIG = 20                                    # more files than this are asked about first
OURS = Path(__file__).resolve().parents[2]
_OFF = stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_HIDDEN
_CLOUD = 0x9000001A                         # OneDrive's mark, which is not a link to another place


def known_folders():
    """Where Windows really keeps Desktop, Downloads and so on. OneDrive often moves them."""
    found = {}
    for name, number in KNOWN.items():
        path = ctypes.c_wchar_p()
        guid = (ctypes.c_byte*16).from_buffer_copy(uuid.UUID(number).bytes_le)
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path)) == 0:
            found[name] = Path(path.value)
        ctypes.windll.ole32.CoTaskMemFree(path)
    return found


def _off_limits():
    """Windows itself, programs and their data, and P-Dive with the key in it."""
    names = ("WINDIR", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA", "LOCALAPPDATA")
    return [Path(os.environ[n]) for n in names if os.environ.get(n)] + [OURS]


def recycle(paths):
    """Windows' own delete with undo. True if everything went to the Recycle Bin."""
    class Operation(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("what", wintypes.UINT), ("source", wintypes.LPCWSTR), ("target", wintypes.LPCWSTR),
                    ("flags", ctypes.c_ushort), ("aborted", wintypes.BOOL), ("names", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
    names = ctypes.create_unicode_buffer("\0".join(map(str, paths)) + "\0\0")
    # Undo allowed, no question and no error box, but Windows warns before anything that would be gone for good.
    op = Operation(None, 3, ctypes.cast(names, wintypes.LPCWSTR), None, 0x40 | 0x10 | 0x400 | 0x4000, False, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.aborted


def _plain(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _link(info):
    return info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT and (info.st_reparse_tag & 0xFFFF0FFF) != _CLOUD


@dataclass(frozen=True)
class Job:
    """One checked file step, ready to run. words is for the user only."""
    do: str
    sources: tuple[Path, ...] = field(default=(), repr=False)
    target: Path | None = field(default=None, repr=False)

    @property
    def words(self):
        """Real names, as they are on the disk."""
        names = ", ".join(p.name for p in self.sources[:4]) + (f" (+{len(self.sources) - 4})" if len(self.sources) > 4 else "")
        short = lambda p: "/".join(p.parts[-2:]) if p.parent.name else str(p)
        where = f" → {self.target.name if self.do == 'rename_file' else short(self.target)}" if self.target else ""
        return f"{names} [{short(self.sources[0].parent)}]{where}" if names else short(self.target)

    @property
    def runs_a_program(self):
        return self.do == "open_file" and any(p.suffix.lower() in PROGRAMS for p in self.sources)


class Several(FileError):
    """More than one file fits. The names are shown to the user, never to a model."""
    def __init__(self, paths):
        super().__init__("several")
        self.paths = paths


class Files:
    def __init__(self, folders=None, off=None, *, bin=recycle, start=None, clock=time.monotonic):
        self.folders = {k: Path(v) for k, v in (known_folders() if folders is None else folders).items()}
        self._off = [Path(p).resolve() for p in (_off_limits() if off is None else off)]
        self._bin, self._start, self._clock = bin, start or os.startfile, clock
        self._undo = [[]]                   # for each goal: (from, to) for a move, (None, to) for something new, (False, to) for a folder to fill

    # Places

    def _allowed(self, path):
        """The real place behind a path, or FileError. Links are followed first, so none can lead out."""
        try:
            real = path.resolve()
        except (OSError, RuntimeError, ValueError):
            raise FileError("outside_folder") from None
        if str(real).startswith("\\\\") or not real.drive or any(real == off or off in real.parents for off in self._off):
            raise FileError("outside_folder")
        # Dot folders hold keys and settings, hidden ones belong to Windows. A user's own folder counts from where it starts.
        homes = [f.resolve() for f in self.folders.values()]
        inside = max((h for h in homes if real == h or h in real.parents), key=lambda h: len(h.parts), default=None)
        at = inside or Path(real.anchor)
        for part in real.relative_to(at).parts:
            at = at/part
            try:
                hidden = os.lstat(at).st_file_attributes & _OFF
            except OSError:
                hidden = False              # not there yet
            if hidden or part.startswith(".") or part.casefold() in {"$recycle.bin", "system volume information"}:
                raise FileError("outside_folder")
        return real

    def _split(self, text):
        """(folder or None, rest) for "Downloads/bills/a.pdf", "D:/films" or just a name."""
        text = text.strip().strip('"“”').replace("\\", "/")
        if text.startswith("/") or any(ord(c) < 32 or c in '<>|"' for c in text):
            raise FileError("outside_folder")
        parts = [p.strip() for p in text.split("/") if p.strip()]
        if not parts or any(p in {"..", "."} for p in parts) or any(":" in p for p in parts[1:]):
            raise FileError("outside_folder")
        head = parts[0].casefold()
        if re.fullmatch(r"[a-z]:", head):
            return Path(head.upper() + "\\"), parts[1:]
        if ":" in head:
            raise FileError("outside_folder")
        head = head.removesuffix(" folder")
        head = SAME.get(head, head)
        return (self.folders[head], parts[1:]) if head in self.folders else (None, parts)

    @staticmethod
    def _entries(folder, everything=False):
        """(path, is it a folder, facts). Links are left out always, hidden things unless everything is wanted."""
        try:
            with os.scandir(folder) as rows:
                for row in rows:
                    try:
                        info = row.stat(follow_symlinks=False)
                        if _link(info) or not everything and (info.st_file_attributes & _OFF or row.name.startswith((".", "~$"))):
                            continue
                        yield Path(row.path), row.is_dir(follow_symlinks=False), info
                    except OSError:
                        continue
        except OSError:
            return

    def _walk(self, roots, folders=False):
        """What is below these folders, nearest first. For searching: it gives up on huge trees."""
        limit, seen, line = self._clock() + SECONDS, 0, [(Path(r), 0) for r in roots]
        while line:
            folder, depth = line.pop(0)
            for path, is_folder, _ in self._entries(folder):
                seen += 1
                if seen > LOOKED_AT or self._clock() > limit:
                    return
                if is_folder and depth < DEPTH and path not in self._off:
                    line.append((path, depth + 1))
                if is_folder == folders:
                    yield path

    def _inside(self, base, parts):
        """base/parts without caring about capitals or signs in the names of the folders."""
        at = base
        for part in parts:
            if not (at/part).is_dir():
                below = [p for p, is_folder, _ in self._entries(at) if is_folder]
                fits = [p for p in below if _plain(p.name) == _plain(part)] or [p for p in below if len(bones(part)) > 2 and bones(p.name) == bones(part)]
                if len(fits) != 1:
                    raise FileError("folder_missing")
                at = fits[0]
            else:
                at = at/part
        return at

    @staticmethod
    def _best(name, paths):
        """The paths whose name fits best: the same, the same without the ending, all words in it, then nearly the same."""
        want, ending = _plain(name), Path(name).suffix.casefold()
        if not want:
            return []
        words, stem = set(want.split()), _plain(Path(name).stem)
        for fits in (lambda p: p.name.casefold() == name.casefold(), lambda p: want in (_plain(p.stem), _plain(p.name)),
                     lambda p: words <= set(_plain(p.name).split()),
                     lambda p: want.replace(" ", "") in _plain(p.name).replace(" ", ""),
                     lambda p: (not ending or p.suffix.casefold() == ending) and SequenceMatcher(None, _plain(p.stem), stem).ratio() > .8):
            if hits := [p for p in paths if fits(p)]:
                return hits
        return []

    @staticmethod
    def _like(name, paths):
        """The same sound in other letters: "बिजली बिल" is "bijli bill.pdf"."""
        want = bones(Path(name).stem)
        same = [p for p in paths if len(want) > 2 and bones(p.stem) == want]
        each = lambda text: {bones(w) for w in TOKEN.findall(text.replace("_", " "))} - {""}
        return same or [p for p in paths if len(want) > 2 and (each(Path(name).stem) <= each(p.stem) or len(want) > 4 and want in bones(p.stem))]

    @staticmethod
    def _said(words, paths):
        """Files whose whole name is in the user's own sentence. For when a model has translated or changed the name."""
        spoken = {w.casefold() for w in TOKEN.findall(words)}
        sounds, hits = {b for w in spoken if len(b := bones(w)) > 1}, []
        for p in paths:
            named = [w for w in TOKEN.findall(p.stem.casefold().replace("_", " ")) if not w.isdigit()]
            exact = all(w in spoken for w in named)     # by sound only is weaker, so that needs more of it
            if (set(named) - GENERAL and len("".join(named)) > 2 and (exact or len(bones("".join(named))) > 3)
                    and all(w in spoken or bones(w) in sounds for w in named)):
                hits.append((len(named), p))
        most = max((n for n, _ in hits), default=0)
        return [p for n, p in hits if n == most]

    @staticmethod
    def _pattern(name, words):
        """Does this file belong to "*photos" or "*.pdf"? "*.png" for "all my photos" means every kind of picture."""
        kind = KINDS.get(name.casefold().lstrip("*. "))
        end = re.fullmatch(r"\*\.(\w+)", name)
        if not kind and end and words and not re.search(rf"\b{end[1]}\b|{SPOKEN_ENDS.get(end[1].casefold(), end[1])}", words, re.I):
            kind = next((k for k in (PHOTOS, VIDEOS, SONGS) if "." + end[1].casefold() in k), None)
        if kind:
            return lambda p: p.suffix.lower() in kind
        pattern = re.compile("".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in name), re.I)
        return lambda p: pattern.fullmatch(p.name)

    def find(self, text, folders=False, words=""):
        """What a name stands for. "Downloads/*.pdf" may be many, "Downloads/newest" is the last one that was added.
        words: what the user said, in case the name was changed on the way."""
        base, parts = self._split(text)
        if not parts:
            return [self._allowed(base)]
        *between, name = parts
        many = "*" in name or "?" in name
        if base is None and not between:
            if many:
                raise FileError("need_folder")  # "*.pdf" everywhere is hardly ever meant
            places = [f for f in self.folders.values() if f.is_dir()]
            some = list(self._walk(places, folders))
            hits = self._best(name, some) or self._like(name, some)
            if not hits and not folders:
                more = list(self._walk(places, True))
                hits = self._best(name, more) or self._like(name, more) or self._said(words, some)
        else:
            if base is None:                    # "bills/a.pdf": some folder called bills
                base, between = self.find(between[0], True)[0], between[1:]
            try:
                home = self._allowed(self._inside(base, between))
            except FileError as exc:
                if exc.code != "folder_missing" or folders:
                    raise
                # The folder is gone, but the user may have named the file itself.
                some = list(self._walk([f for f in self.folders.values() if f.is_dir()]))
                hits = self._said(words, [p for p in some if not many or self._pattern(name, words)(p)]) or ([] if many else self._best(name, some))
                if not hits:
                    raise FileError("source_missing") from None
                return self._chosen(hits, many)
            rows = list(self._entries(home))
            if many:
                fits = self._pattern(name, words)
                hits = [p for p, is_folder, _ in rows if not is_folder and fits(p)]
            elif name.casefold() in {"newest", "latest", "last"}:
                last = max(((info.st_mtime, p) for p, is_folder, info in rows if not is_folder and p.suffix.lower() not in PARTIAL), default=None)
                hits = [last[1]] if last else []
            else:
                near, deep = [p for p, is_folder, _ in rows if is_folder or not folders], list(self._walk([home], folders))
                hits = self._best(name, near) or self._best(name, deep) or self._like(name, near) or self._like(name, deep)
                if not hits and not folders:
                    hits = self._said(words, near) or self._said(words, deep)
                if not hits and not folders and name.casefold() in KINDS:       # "Downloads/photos", and there is no such folder
                    many, hits = True, [p for p, is_folder, _ in rows if not is_folder and p.suffix.lower() in KINDS[name.casefold()]]
        if not hits:
            raise FileError("folder_missing" if folders else "file_missing")
        return self._chosen(hits, many)

    def _chosen(self, hits, many):
        hits = sorted({self._allowed(p) for p in hits})
        if len(hits) > MOST:
            raise FileError("too_many")
        if len(hits) > 1 and not many:
            raise Several(hits[:8])
        return hits

    def folder(self, text):
        """A folder to put something in. A new one is made only as the last part of a place that exists."""
        base, parts = self._split(text)
        if base is None:
            base, parts = self.find(parts[0], True)[0], parts[1:]
        try:
            home = self._allowed(self._inside(base, parts))
        except FileError as exc:
            if exc.code != "folder_missing" or not parts:
                raise
            home = self._allowed(self._allowed(self._inside(base, parts[:-1]))/self._name(parts[-1]))
        if home.exists() and not home.is_dir():
            raise FileError("folder_missing")
        return home

    @staticmethod
    def _name(name):
        name = name.strip()
        if (not name or name != name.rstrip(" .") or len(name) > 200 or any(c in '\\/:*?"<>|' or ord(c) < 32 for c in name)
                or name.startswith(".") or re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name, re.I)):
            raise FileError("bad_name")
        return name

    @staticmethod
    def _free(path):
        """path, or the same with (2), (3) ... if there is one already."""
        if not path.exists():
            return path
        stem, ending = (path.name, "") if path.is_dir() else (path.stem, path.suffix)
        return next(p for n in range(2, 10000) if not (p := path.with_name(f"{stem} ({n}){ending}")).exists())

    # Steps

    def plan(self, do, text, to="", words=""):
        """Check a step and find its files. Nothing is changed. Raises FileError. words: the user's own, if a name was changed on the way."""
        if do == "new_folder":
            base, parts = self._split(text)
            base = base or self.folders.get("desktop")
            if base is None or not parts:
                raise FileError("bad_name")
            target = self._allowed(self._allowed(self._inside(base, parts[:-1]))/self._name(parts[-1]))
            if target.exists():
                raise FileError("file_exists")
            return Job(do, (), target)
        sources = tuple(self.find(text, words=words))
        kept = [f.resolve() for f in self.folders.values()] + self._off
        if do not in {"open_file", "show_file"} and any(p == Path(p.anchor) or p in kept or any(p in k.parents for k in kept) for p in sources):
            raise FileError("outside_folder")       # Desktop itself, or a folder with P-Dive or Windows in it
        if do == "copy_file" or do == "move_file" or do == "unzip_file":
            if do == "unzip_file" and (len(sources) != 1 or not zipfile.is_zipfile(sources[0])):
                raise FileError("not_zip")
            if not to and do != "unzip_file":
                raise FileError("need_target")
            target = self.folder(to) if to else self._allowed(self._free(sources[0].with_suffix("")))
            if any(p == target or p in target.parents for p in sources):
                raise FileError("into_itself")
            if do == "move_file" and all(p.parent == target for p in sources):
                raise FileError("already_there")
            return Job(do, sources, target)
        if do == "rename_file":
            old, name = sources[0], self._name(to)
            if len(sources) != 1:
                raise FileError("several")
            if old.is_file() and Path(name).suffix.casefold() != old.suffix.casefold():
                if re.search(r"\.[a-z]\w{1,4}$", name, re.I):
                    raise FileError("bad_name")     # another ending makes a file useless, or a program
                name += old.suffix                  # "iska naam bill rakho" does not mean: without .pdf
            target = old.with_name(name)
            if target.exists() and name.casefold() != old.name.casefold():
                raise FileError("file_exists")
            return Job(do, sources, target)
        if do == "zip_file":
            first = sources[0]
            name = self._name(to) if to else first.stem if len(sources) == 1 else first.parent.name
            return Job(do, sources, self._free(first.parent/(name.removesuffix(".zip") + ".zip")))
        if do != "delete_file" and len(sources) != 1:
            raise FileError("several")
        return Job(do, sources)

    def run(self, job, stop):
        """Do it. Returns how many things were done. Stop leaves no half files behind."""
        if not all(p.exists() for p in job.sources):
            raise FileError("file_missing")
        if job.do == "open_file":
            self._start(str(job.sources[0]))
            return 1
        if job.do == "show_file":
            subprocess.Popen(f'explorer.exe /select,"{job.sources[0]}"', close_fds=True)
            return 1
        if job.do == "delete_file":
            if not self._bin(job.sources) or any(p.exists() for p in job.sources):
                raise FileError("file_locked")
            self._undo = [[]]                   # Windows gives it back from the Recycle Bin
            return len(job.sources)
        done, count = [], 0
        try:
            if job.do in {"new_folder", "copy_file", "move_file", "unzip_file"} and not job.target.exists():
                job.target.mkdir()
                done.append((False, job.target))
            if job.do == "rename_file":
                os.rename(job.sources[0], job.target)
                done.append((job.sources[0], job.target))
            elif job.do == "zip_file":
                self._zip(job.sources, job.target, stop)
                done.append((None, job.target))
            elif job.do == "unzip_file":
                self._unzip(job.sources[0], job.target, stop, done)
            elif job.do in {"copy_file", "move_file"}:
                for source in job.sources:
                    if stop.is_set():
                        raise FileError("stopped")
                    target = self._free(job.target/source.name)
                    (self._copy if job.do == "copy_file" else self._move)(source, target, stop)
                    done.append((None if job.do == "copy_file" else source, target))
                    count += 1
            return count or 1
        except FileExistsError:
            raise FileError("file_exists") from None
        except (zipfile.BadZipFile, NotImplementedError, EOFError):
            raise FileError("not_zip") from None
        except OSError as exc:
            raise FileError("disk_full" if exc.errno == 28 or getattr(exc, "winerror", 0) in {39, 112} else "file_locked") from None
        finally:
            self._undo[-1] += done              # also what was done before it was stopped

    def _copy(self, source, target, stop):
        try:
            if source.is_dir():
                target.mkdir()
                for path, _, _ in list(self._entries(source, True)):
                    self._copy(path, target/path.name, stop)
                return
            with source.open("rb") as a, target.open("xb") as b:
                while block := a.read(4 << 20):
                    if stop.is_set():
                        raise FileError("stopped")
                    b.write(block)
            shutil.copystat(source, target)
            if source.stat().st_size != target.stat().st_size:
                raise FileError("file_locked")
        except FileExistsError:                 # somebody else's file, so it stays
            raise
        except BaseException:
            shutil.rmtree(target, True) if target.is_dir() else target.unlink(missing_ok=True)
            raise

    def _move(self, source, target, stop):
        if source.drive.casefold() == target.drive.casefold():
            os.rename(source, target)           # on Windows this fails rather than overwrites
            return
        if source.is_dir() and any(_link(os.lstat(Path(at)/n)) for at, folders, files in os.walk(source) for n in folders + files):
            raise FileError("file_locked")      # links would not be copied, so nothing is taken away
        self._copy(source, target, stop)
        shutil.rmtree(source) if source.is_dir() else source.unlink()

    def _all(self, path):
        """Every file of a folder, for packing. No limits here: a zip with parts missing would be worse than a slow one."""
        if path.is_file():
            yield path
        else:
            for below, _, _ in self._entries(path, True):
                yield from self._all(below)

    def _zip(self, sources, target, stop):
        try:
            with zipfile.ZipFile(target, "x", zipfile.ZIP_DEFLATED) as pack:
                for source in sources:
                    for path in self._all(source):
                        if stop.is_set():
                            raise FileError("stopped")
                        pack.write(path, path.relative_to(source.parent))
        except FileExistsError:
            raise
        except BaseException:
            target.unlink(missing_ok=True)
            raise

    def _unzip(self, source, target, stop, done):
        with zipfile.ZipFile(source) as pack:
            rows = pack.infolist()
            if len(rows) > 20000 or sum(r.file_size for r in rows) > shutil.disk_usage(target).free - (1 << 30):
                raise FileError("disk_full")
            if any(r.flag_bits & 1 for r in rows):
                raise FileError("zip_password")
            for row in rows:
                if stop.is_set():
                    raise FileError("stopped")
                parts = [p for p in re.split(r"[\\/]", row.filename) if p]
                place = target.joinpath(*parts)
                if ".." in parts or ":" in row.filename or target not in place.resolve().parents:
                    raise FileError("outside_folder")
                if row.is_dir():
                    place.mkdir(parents=True, exist_ok=True)
                    continue
                place.parent.mkdir(parents=True, exist_ok=True)
                place = self._free(place)
                done.append((None, place))
                with pack.open(row) as a, place.open("xb") as b:
                    shutil.copyfileobj(a, b, 1 << 20)

    def begin(self):
        """A new goal starts. Undo takes back all file steps of one goal together."""
        self._undo = [*[group for group in self._undo if group][-9:], []]

    def undo(self):
        """Take back the file steps of the last goal that had any. What was new goes to the Recycle Bin."""
        steps = next((group for group in self._undo[::-1] if group), None)
        if not steps:
            raise FileError("no_undo")
        olds, news = {old for old, _ in steps if old}, {new for _, new in steps}
        if any(not new.exists() and new not in olds or old and old.exists() and old not in news and old.name.casefold() != new.name.casefold()
               for old, new in steps):
            raise FileError("no_undo")          # somebody changed it since
        self._undo = [group for group in self._undo if group is not steps] or [[]]
        for old, new in steps[::-1]:
            if old:
                self._move(new, old, _Never)
        fresh = [new for old, new in steps if not old]
        # A folder made for these steps stays if something else is in it by now.
        kept = {new for old, new in steps if old is False and any(p not in fresh for p in new.iterdir())}
        whole = [p for p in fresh if p.is_dir() and p not in kept]
        gone = [p for p in fresh if p not in kept and not any(w in p.parents for w in whole)]
        if gone and not self._bin(gone):
            raise FileError("file_locked")
        return len(steps)

    # Downloads

    def downloads(self):
        """What is in Downloads now, so that a new file can be told apart later."""
        home = self.folders.get("downloads")
        return {p: info.st_size for p, is_folder, info in self._entries(home) if not is_folder} if home else {}

    def downloading(self, before):
        """(finished files that are new since then, bytes of what is still on its way or None)."""
        now = self.downloads()
        going = [size for p, size in now.items() if p.suffix.lower() in PARTIAL and before.get(p) != size]
        fresh = [p for p, size in now.items() if p.suffix.lower() not in PARTIAL and size and p not in before]
        return fresh, sum(going) if going else None


class _Never:
    @staticmethod
    def is_set():
        return False
