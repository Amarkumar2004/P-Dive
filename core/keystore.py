"""Save and read the API key. It is encrypted by Windows (DPAPI), and only this Windows user on this PC can decrypt it."""
import ctypes
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
import json

from core.contracts import RequestError
from core.settings import ROOT

PATH = ROOT/"storage"/"key.dpapi"
OLD = "gemini.dpapi"                    # beside it, from before other services were possible: only the key


@dataclass(frozen=True)
class Saved:
    key: str = field(repr=False)
    service: str = "gemini"
    model: str = ""                     # empty: the usual one of that service
    address: str = ""                   # only for a service that P-Dive does not know


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _protect(name, raw):
    """Run one DPAPI call. None means Windows refused."""
    buffer = ctypes.create_string_buffer(raw, len(raw))
    source, result = _Blob(len(raw), ctypes.addressof(buffer)), _Blob()
    crypt, kernel = ctypes.WinDLL("crypt32"), ctypes.WinDLL("kernel32")
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    if not getattr(crypt, name)(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        return None
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(result.data)


def save(key, path=PATH, *, service="gemini", model="", address=""):
    """Replace the saved key. ValueError means this cannot be a key, and the old one stays."""
    key = key.strip()
    if not (service == "custom" and not key or 16 <= len(key) <= 500 and key.isascii() and key.isprintable() and " " not in key):
        raise ValueError("not a key")
    sealed = _protect("CryptProtectData", json.dumps(asdict(Saved(key, service, model, address))).encode("utf-16-le"))
    if not sealed:
        raise OSError("Windows protection failed")
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".new")
    fresh.write_text(sealed.hex(), encoding="ascii")
    fresh.replace(path)
    path.with_name(OLD).unlink(missing_ok=True)


def load(path=PATH):
    """The key is returned to the caller only. Errors never contain any part of it."""
    try:
        path = path if path.exists() else path.with_name(OLD)
        raw = _protect("CryptUnprotectData", bytes.fromhex(path.read_text(encoding="ascii").strip()))
        text = raw.decode("utf-16-le").strip() if raw else ""
        saved = Saved(**json.loads(text)) if text.startswith("{") else Saved(text)
    except (OSError, ValueError, TypeError):
        raise RequestError("missing_key") from None
    if not saved.key and saved.service != "custom":
        raise RequestError("missing_key")
    return saved


def exists(path=PATH):
    return path.exists() or path.with_name(OLD).exists()


def remove(path=PATH):
    for file in (path, path.with_name(OLD), path.with_suffix(".new")):
        file.unlink(missing_ok=True)
