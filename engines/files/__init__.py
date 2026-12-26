"""Move files inside one test folder. No deletion, no overwriting and no other location."""
from hashlib import sha256
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]/"storage"/"sandbox"


class FileError(Exception):
    """Holds a fixed reason code."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def digest(path):
    with path.open("rb") as file:
        value = sha256()
        while block := file.read(1 << 20):
            value.update(block)
    return value.hexdigest()


class Sandbox:
    def __init__(self, root=ROOT):
        self.root = Path(root)

    def path(self, name):
        """A direct child of the folder. Separators, drives, streams and links are refused."""
        if not name or name != name.strip(" .") or any(c in '\\/:*?"<>|' or ord(c) < 32 for c in name):
            raise FileError("outside_folder")
        path = self.root/name
        if path.is_symlink() or path.resolve().parent != self.root.resolve():
            raise FileError("outside_folder")
        return path

    def move(self, file, folder):
        """Return True only after the new file is confirmed to have the old content."""
        source, target = self.path(file), self.path(folder)
        if not source.is_file():
            raise FileError("file_missing")
        if not target.is_dir():
            raise FileError("folder_missing")
        destination = target/source.name
        if destination.exists():
            raise FileError("file_exists")
        before = digest(source)
        try:
            os.rename(source, destination)      # on Windows this fails rather than overwrites
        except FileExistsError:
            raise FileError("file_exists") from None
        except OSError:
            raise FileError("file_locked") from None
        return not source.exists() and digest(destination) == before


def prepare(root=ROOT):
    """Create sample content for trying P-Dive. Existing files are left alone."""
    root = Path(root)
    (root/"Done").mkdir(parents=True, exist_ok=True)
    samples = {
        "note.txt": "P-Dive test note\n",
        "test.html": """<!doctype html><meta charset="utf-8"><title>P-Dive test page</title>
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<style>body{font:20px Segoe UI;margin:40px}input,button{font:inherit;padding:8px}</style>
<h1>P-Dive test page</h1><label>Search <input id="q" aria-label="Search box"></label> <button id="go">Find</button>
<p id="r" role="status">No search yet</p>
<script>go.onclick=()=>{const w=["apple","banana","mango"],t=q.value.trim().toLowerCase();
r.textContent=w.includes(t)?"Found: "+t:"Not found"}</script>
"""}
    for name, content in samples.items():
        if not (root/name).exists():
            (root/name).write_text(content, encoding="utf-8")
    return root
