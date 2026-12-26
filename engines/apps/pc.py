"""The PC itself: loudness, brightness, playing, screenshots, clipboard, lock and shut down. A fixed list, no free commands."""
import ctypes
from ctypes import wintypes
from datetime import datetime
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import winreg

SYSTEM = ("volume", "mute", "unmute", "brightness", "play_pause", "next_track", "previous_track", "screenshot", "lock", "sleep",
          "shutdown", "restart", "cancel_shutdown", "show_desktop")
POWER = {"sleep", "shutdown", "restart"}    # these end the user's work, so they are always asked about
DELAY = 30                                  # seconds before Windows shuts down, so that it can still be called off
_HIDE = subprocess.CREATE_NO_WINDOW


class _Battery(ctypes.Structure):
    _fields_ = [("plugged", ctypes.c_byte), ("flag", ctypes.c_byte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_byte),
                ("left", wintypes.DWORD), ("full", wintypes.DWORD)]


def facts():
    """What a clock and a battery sign show. Sent with a goal, so "time kya hua hai" needs no look at the taskbar."""
    battery = _Battery()
    known = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(battery)) and battery.percent <= 100
    return {"time": datetime.now().strftime("%A %d %B %Y, %H:%M"),
            **({"battery": f"{battery.percent}%{', charging' if battery.plugged == 1 else ''}"} if known else {})}


def _powershell(script, timeout=15):
    """Only fixed scripts of this file come here, never words of a model."""
    path = os.path.join(os.environ["WINDIR"], "System32/WindowsPowerShell/v1.0/powershell.exe")
    done = subprocess.run([path, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, timeout=timeout, creationflags=_HIDE)
    return done.returncode == 0, done.stdout.decode("utf-8", "replace").strip()


def _monitors(percent):
    """Screens on a cable are asked directly. Returns the level of the last one that took it, or None."""
    user, api = ctypes.WinDLL("user32"), ctypes.WinDLL("dxva2")

    class Screen(ctypes.Structure):
        _fields_ = [("handle", wintypes.HANDLE), ("name", wintypes.WCHAR*128)]
    found, level = [], None
    each = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.LPARAM)(lambda m, *_: found.append(m) or True)
    user.EnumDisplayMonitors(None, None, each, 0)
    for monitor in found:
        count = wintypes.DWORD()
        if not api.GetNumberOfPhysicalMonitorsFromHMONITOR(ctypes.c_void_p(monitor), ctypes.byref(count)) or not count.value:
            continue
        screens = (Screen*count.value)()
        if not api.GetPhysicalMonitorsFromHMONITOR(ctypes.c_void_p(monitor), count, screens):
            continue
        for screen in screens:
            low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
            handle = wintypes.HANDLE(screen.handle)
            read = lambda: api.GetMonitorBrightness(handle, ctypes.byref(low), ctypes.byref(now), ctypes.byref(high)) and high.value > low.value
            if read() and api.SetMonitorBrightness(handle, low.value + (high.value - low.value)*percent//100):
                time.sleep(.2)
                level = (now.value - low.value)*100//(high.value - low.value) if read() else percent
        api.DestroyPhysicalMonitors(count, screens)
    return level


def brightness(percent):
    """Built-in screens first, then those on a cable. Returns the level read back, or None."""
    script = (f"$m=Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop|Select -First 1;"
              f"Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{{Timeout=0;Brightness={int(percent)}}}|Out-Null;"
              "Start-Sleep -Milliseconds 300;"
              "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness|Select -First 1).CurrentBrightness")
    try:
        ok, out = _powershell(script)
    except subprocess.TimeoutExpired:
        return None
    return int(out) if ok and out.isdigit() else _monitors(int(percent))


class Dimmer:
    """For a screen that takes no brightness: Windows draws the picture darker, as its magnifier can. It ends with P-Dive, and never
    goes above the real level."""
    GRID = ctypes.c_float*25
    LEAST = .4                              # at 0 percent the screen must still be readable

    def __init__(self):
        self.on, self._jobs = False, None

    @staticmethod
    def _shares(level):
        return Dimmer.GRID(*[(level if row < 3 else 1.0) if row == column else 0.0 for row in range(5) for column in range(5)])

    def _now(self, api):
        held = self.GRID()
        return [round(v, 2) for v in held] if api.MagGetFullscreenColorEffect(ctypes.byref(held)) else None

    def set(self, percent):
        """True if the screen shows it. Windows ties this to one thread, which has to stay: it takes every change."""
        if self._jobs is None:
            self._jobs = queue.Queue()
            threading.Thread(target=self._serve, args=(self._jobs,), name="pdive-dimmer", daemon=True).start()
        answer = queue.Queue()
        self._jobs.put((percent, answer))
        try:
            return answer.get(timeout=3)
        except queue.Empty:
            return False

    def _serve(self, jobs):
        try:
            api = ctypes.WinDLL("Magnification.dll")
            ready = bool(api.MagInitialize())
        except (OSError, AttributeError):
            ready = False
        while True:
            percent, answer = jobs.get()
            answer.put(ready and self._apply(api, percent))

    def _apply(self, api, percent):
        wanted = self._shares(self.LEAST + (1 - self.LEAST)*percent/100)
        if not self.on and self._now(api) != list(self._shares(1.0)):
            return False                    # the user has colours of their own there, for example a colour filter
        self.on = bool(api.MagSetFullscreenColorEffect(ctypes.byref(wanted))) or self.on
        return self._now(api) == [round(v, 2) for v in wanted]


DIMMER = Dimmer()


def screenshot(folder):
    """The whole screen as a picture in Pictures/Screenshots. It stays on this PC."""
    from mss import MSS
    from mss.tools import to_png
    folder.mkdir(parents=True, exist_ok=True)
    path = folder/f"P-Dive {datetime.now():%Y-%m-%d %H-%M-%S}.png"
    with MSS() as source:
        shot = source.grab(source.monitors[0])
        to_png(shot.rgb, shot.size, output=str(path))
    return path


def copy_text(text):
    """Put words on the clipboard. True if they are really there."""
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = user.SetClipboardData.restype = ctypes.c_void_p
    kernel.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = kernel.GlobalFree.argtypes = [ctypes.c_void_p]
    user.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    user.OpenClipboard.argtypes = [wintypes.HWND]
    data = (text + "\0").encode("utf-16-le")
    for _ in range(20):                     # another program may be using it just now
        if user.OpenClipboard(None):
            break
        time.sleep(.05)
    else:
        return False
    try:
        user.EmptyClipboard()
        block = kernel.GlobalAlloc(2, len(data))
        ctypes.memmove(kernel.GlobalLock(block), data, len(data))
        kernel.GlobalUnlock(block)
        if not user.SetClipboardData(13, block):
            kernel.GlobalFree(block)
            return False
        return True
    finally:
        user.CloseClipboard()


class PC:
    """run is the helper, folders the user's known folders. Returns (code, what the model may know about the result)."""
    def __init__(self, run, folders):
        self._run, self._folders = run, folders

    def arrange(self, window, how, stop):
        return self._run("arrange", {"window": window.request, "guard": True, "stop": stop.name, "how": how})["code"]

    def do(self, what, amount, stop):
        if what in {"volume", "mute", "unmute"}:
            more = {"percent": amount} if what == "volume" else {"mute": what == "mute"}
            reply = self._run("loudness", {"stop": stop.name, **more})
            return reply["code"], f"the volume of the PC is {reply.get('level')}%{', muted' if reply.get('muted') else ''}"
        if what in {"play_pause", "next_track", "previous_track"}:
            return self._run("media", {"stop": stop.name, "key": what})["code"], "the key was sent to whatever plays"
        if what == "brightness":
            amount = max(0, min(100, amount))
            level = brightness(amount)
            if level is not None:
                return "done", f"the brightness is {level}%"
            if DIMMER.set(amount):
                return "done", f"this screen has no brightness control, so its picture was made darker instead: {amount}% on that scale, 100% is the normal picture"
            return "told", "not done: Windows can not set the brightness of this screen. Try the Brightness slider in Display settings, if there is one"
        if what == "screenshot":
            if "pictures" not in self._folders:
                return "unsupported", ""
            screenshot(self._folders["pictures"]/"Screenshots")
            return "done", "saved in Pictures/Screenshots"
        if what == "lock":
            return "done" if ctypes.windll.user32.LockWorkStation() else "error", "locked"
        if what == "sleep":
            # A moment later, so that this step can still be reported, and stopped.
            threading.Timer(3, lambda: stop.is_set() or ctypes.windll.powrprof.SetSuspendState(0, 0, 0)).start()
            return "done", "the PC goes to sleep in 3 seconds"
        if what in {"shutdown", "restart"}:
            code = subprocess.run(["shutdown", "/s" if what == "shutdown" else "/r", "/t", str(DELAY)], capture_output=True, creationflags=_HIDE).returncode
            return ("done" if code == 0 else "error"), f"in {DELAY} seconds. It can still be called off with cancel_shutdown"
        if what == "cancel_shutdown":
            code = subprocess.run(["shutdown", "/a"], capture_output=True, creationflags=_HIDE).returncode
            return ("done", "called off") if code == 0 else ("error", "")
        return "unsupported", ""


# Starting together with Windows: one entry of this Windows user, set and removed only by the switch in the settings.
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
LAUNCHER = Path(__file__).resolve().parents[2]/"P-Dive.exe"


def starts_with_windows(run=RUN):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run) as key:
            return winreg.QueryValueEx(key, "P-Dive")[0] == f'"{LAUNCHER}"'
    except OSError:
        return False


def start_with_windows(on, run=RUN):
    """True if it is as wanted now."""
    if on and not LAUNCHER.exists():
        return False
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, run) as key:
            if on:
                winreg.SetValueEx(key, "P-Dive", 0, winreg.REG_SZ, f'"{LAUNCHER}"')
            elif starts_with_windows(run):
                winreg.DeleteValue(key, "P-Dive")
    except OSError:
        pass
    return starts_with_windows(run) == bool(on)
