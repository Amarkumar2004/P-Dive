"""Apps from the Start menu, and web pages. Names are matched here, so the list never leaves this PC."""
import json
import os
import re
import subprocess
import threading
from urllib.parse import urlsplit

from engines.apps import APPS
from engines.planner.language import bones, normalize

# An uninstaller or a reset cannot be undone, so these are for the user's own hands.
KEPT_OUT = re.compile(r"uninstall|\breset\b", re.I)
# These can run any command. The user may name one, but a model has to ask first, and P-Dive never works inside them.
POWERFUL = re.compile(r"command prompt|power ?shell|terminal|git (bash|cmd)|\bwsl\b|ubuntu|registry|developer|native tools|cross tools|credential|\brun\b|computer management", re.I)
SIDE = re.compile(r"\b(help|manuals?|docs|documentation|release notes|read ?me|website|what is new|additional tools|skinned|preferences)\b", re.I)
# Other names people use, as they are said. Other Hindi spellings are found by their consonants.
ALIASES = {normalize(said): names for says, names in (
    ("chrome|krom|क्रोम|गूगल क्रोम|गुगल क्रोम", ("Google Chrome",)), ("edge|एज|माइक्रोसॉफ्ट एज", ("Microsoft Edge",)), ("ms word|microsoft word|वर्ड|एमएस वर्ड", ("Word",)),
    ("ms excel|microsoft excel|एक्सेल", ("Excel",)), ("ppt|microsoft powerpoint|पावरपॉइंट|पावर पॉइंट|पीपीटी", ("PowerPoint",)),
    ("photo|gallery|फोटो|फोटोज|गैलरी", ("Photos",)), ("store|app store|स्टोर|माइक्रोसॉफ्ट स्टोर", ("Microsoft Store",)), ("vlc player|वीएलसी|वीएलसी प्लेयर", ("VLC media player",)),
    ("vs code|vscode|visual studio code|वीएस कोड", ("Visual Studio Code",)), ("paint|ms paint|पेंट", ("Paint",)), ("clock|alarm|घड़ी|अलार्म", ("Clock",)),
    ("teams|टीम्स", ("Microsoft Teams (personal)", "Microsoft Teams")), ("cmd|सीएमडी|कमांड प्रॉम्प्ट", ("Command Prompt",)),
    ("terminal|टर्मिनल", ("Terminal", "Windows Terminal", "Windows PowerShell")), ("snipping|snip|स्निपिंग टूल", ("Snipping Tool",)),
    ("टास्क मैनेजर|taskmanager", ("Task Manager",)), ("मेल|email|ईमेल", ("Mail", "Outlook")), ("spotify|स्पॉटिफाई|स्पोटिफाई", ("Spotify",)),
    ("epic|epic games|एपिक गेम्स", ("Epic Games Launcher",)), ("riot|रायट", ("Riot Client",)), ("वैलोरेंट|वेलोरेंट|वैलोरैंट|valo", ("VALORANT",))) for said in says.split("|")}
_cache, _looked, _reading = {}, {}, threading.Lock()


def installed(refresh=False):
    """Start menu name -> app id. Windows' own command, no extra package."""
    global _cache
    with _reading:                          # the first question waits for the list that is on its way, instead of starting a second one
        if _cache and not refresh:
            return _cache
        script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
        try:
            out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                                 timeout=20, creationflags=subprocess.CREATE_NO_WINDOW).stdout
            rows = json.loads(out.decode("utf-8", "replace") or "[]")
        except (OSError, subprocess.SubprocessError, ValueError):
            return _cache
        fresh = {}
        for row in rows if isinstance(rows, list) else [rows]:
            if not KEPT_OUT.search(row["Name"]) and not re.match(r"https?:", row["AppID"]):
                fresh.setdefault(row["Name"], row["AppID"])
        _cache = fresh or _cache
        return _cache


def find(wanted, names):
    """The one name that fits: exact, then by first word, then as whole words inside. None if none or several fit."""
    want = " ".join(re.findall(r"\w+", wanted.casefold()))
    if not want:
        return None
    plain = {name: " ".join(re.findall(r"\w+", name.casefold())) for name in names}
    for fits in (lambda n: n == want, lambda n: n.startswith(want + " "), lambda n: f" {want} " in f" {n} ",
                 lambda n: f" {n} " in f" {want} "):
        hits = [name for name, text in plain.items() if text and fits(text)]
        if hits:
            shortest = min(hits, key=len)
            return shortest if len(hits) == 1 or sum(len(h) == len(shortest) for h in hits) == 1 else None
    return None


def powerful(wanted):
    """Is this a program that can run any command?"""
    return bool(POWERFUL.search(" ".join([wanted, *ALIASES.get(normalize(wanted.strip()), ())])))


def _match(wanted, apps):
    """The full name in the list: as it is, by another name, or in Hindi letters or another spelling."""
    names = [n for n in apps if not SIDE.search(n) or SIDE.search(wanted)]
    for name in ALIASES.get(normalize(wanted), ()):
        if name in apps:
            return name
    if name := find(wanted, names):
        return name
    sound = lambda text: bones(text).replace("c", "k").replace("y", "")
    want = sound(wanted)
    alike = [n for n in names if sound(n) == want] if len(want) > 2 else []
    return alike[0] if len(alike) == 1 else None


def resolve(wanted, listed=installed):
    """(name, start) for an app the user or model named, or None."""
    wanted = wanted.strip()
    if wanted.casefold() in {"browser", "web browser", "internet", "internet browser"}:
        wanted = "Chrome" if find("Chrome", listed()) else "Edge"
    if KEPT_OUT.search(wanted):
        return None
    for name, app in APPS.items():
        if wanted.casefold() in (name.casefold(), *app.aliases) or normalize(wanted) in map(normalize, app.aliases):
            from engines.apps import launch
            return name, lambda: launch(name)
    apps = listed()
    name = _match(wanted, apps)
    if name is None and listed is installed and not _looked.get(wanted):
        _looked[wanted] = True              # it may have been installed a moment ago. Asked once for each name
        name = _match(wanted, apps := installed(True))
    if name and POWERFUL.search(name) and not powerful(wanted):
        return None                         # only by its own name, never by a word that happens to fit
    return (name, lambda: os.startfile("shell:AppsFolder\\" + apps[name])) if name else None


def here(name):
    """The full name of an app in the list that was read last, or None. It never waits for Windows."""
    found = resolve(name, lambda: _cache)
    return found and found[0]


def host(url):
    """The host of a plain web address, or None for anything else."""
    try:
        parts = urlsplit(url)
        name = parts.hostname
        if (parts.scheme not in {"http", "https"} or not name or parts.username or parts.password or len(url) > 1500
                or not url.isascii() or not url.isprintable() or " " in url or "." not in name
                or re.fullmatch(r"[\d.]+", name) or name.endswith((".local", ".internal", ".lan"))):
            return None
        return name.removeprefix("www.")
    except ValueError:
        return None
