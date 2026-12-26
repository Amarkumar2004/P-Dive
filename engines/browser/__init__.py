"""Open web pages in the user's Chrome, and local HTML files from the test folder."""
import os
from pathlib import Path
import subprocess
import webbrowser

from engines.files import FileError


def open_page(name, sandbox, start=None):
    path = sandbox.path(name)
    if path.suffix.lower() not in {".html", ".htm"}:
        raise FileError("outside_folder")
    if not path.is_file():
        raise FileError("file_missing")
    (start or os.startfile)(str(path))


def chrome():
    """Path of Chrome, or None."""
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        path = Path(os.environ.get(base, "")) / "Google/Chrome/Application/chrome.exe"
        if path.is_file():
            return path
    return None


def visit(url):
    """A new tab in the Chrome window that is already open. Without Chrome, the default browser. The caller has checked the address."""
    if not (path := chrome()):
        return webbrowser.open(url)
    clean = {k: v for k, v in os.environ.items() if k.upper() not in {"GEMINI_API_KEY", "GOOGLE_API_KEY"}}
    subprocess.Popen([str(path), url], env=clean, close_fds=True)
    return True
