"""A short fixed list of things P-Dive may open. No free-form commands or arguments."""
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess


@dataclass(frozen=True)
class App:
    aliases: tuple[str, ...]
    target: str                 # a program inside the Windows folder, or an ms-settings page


APPS = {
    "Notepad": App(("notepad", "नोटपैड"), "System32/notepad.exe"),
    "Calculator": App(("calculator", "calc", "कैलकुलेटर"), "System32/calc.exe"),
    "File Explorer": App(("explorer", "file explorer", "files", "file manager", "my computer", "this pc", "एक्सप्लोरर", "फाइल एक्सप्लोरर", "फाइल मैनेजर",
                          "माय कंप्यूटर"), "explorer.exe"),
    "Recycle Bin": App(("recycle bin", "recyclebin", "रीसायकल बिन", "रिसाइकिल बिन"), "shell:RecycleBinFolder"),
    "Sound settings": App(("sound settings", "sound setting", "साउंड सेटिंग", "साउंड सेटिंग्स"), "ms-settings:sound"),
    "Microphone privacy settings": App(
        ("microphone settings", "microphone setting", "microphone privacy", "माइक सेटिंग", "माइक सेटिंग्स"),
        "ms-settings:privacy-microphone"),
    **{name: App((name.casefold(), name.casefold().removesuffix("s"), *more), "ms-settings:" + page) for name, page, *more in (
        ("Bluetooth settings", "bluetooth", "ब्लूटूथ सेटिंग", "ब्लूटूथ सेटिंग्स"), ("Wifi settings", "network-wifi", "wi-fi settings", "वाईफाई सेटिंग", "वाईफाई सेटिंग्स"),
        ("Network settings", "network"), ("Hotspot settings", "network-mobilehotspot"), ("Airplane mode settings", "network-airplanemode"),
        ("Display settings", "display", "screen settings"), ("Night light settings", "nightlight"), ("Battery settings", "batterysaver", "power settings"),
        ("Update settings", "windowsupdate", "windows update"), ("Installed apps settings", "appsfeatures", "apps settings"),
        ("Default apps settings", "defaultapps"), ("Wallpaper settings", "personalization-background", "background settings"),
        ("Theme settings", "themes", "dark mode settings", "color settings"), ("Taskbar settings", "taskbar"), ("Storage settings", "storagesense"),
        ("Date and time settings", "dateandtime", "time settings"), ("Language settings", "regionlanguage", "keyboard settings"),
        ("Notification settings", "notifications"), ("Mouse settings", "mousetouchpad"), ("Touchpad settings", "devices-touchpad"),
        ("Printer settings", "printers"), ("About settings", "about", "about this pc"))},
    "Settings": App(("settings", "setting", "सेटिंग", "सेटिंग्स"), "ms-settings:"),
}


def launch(name):
    target = APPS[name].target
    if target.startswith(("ms-settings:", "shell:")):
        os.startfile(target)
        return
    clean = {k: v for k, v in os.environ.items() if k.upper() not in {"GEMINI_API_KEY", "GOOGLE_API_KEY"}}
    subprocess.Popen([str(Path(os.environ["WINDIR"])/target)], env=clean, close_fds=True)
