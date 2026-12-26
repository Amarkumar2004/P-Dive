"""Stop signals. The global hotkey runs on its own thread, and the helper reads the keys itself."""
import ctypes
from ctypes import wintypes
import os
import threading
import time
from uuid import uuid4

HOTKEY, OPEN_KEY = "Ctrl+Alt+X", "Ctrl+Shift+Space"
_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel.CreateEventW.restype = wintypes.HANDLE
_kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
for _name in ("SetEvent", "ResetEvent"):
    getattr(_kernel, _name).argtypes = [wintypes.HANDLE]
_kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]


class StopSignal:
    """A named Windows event, so the helper process sees a stop between any two inputs."""
    def __init__(self):
        self.name = f"Local\\PDive.Stop.{os.getpid()}.{uuid4().hex}"
        self._handle = _kernel.CreateEventW(None, True, False, self.name)
        if not self._handle:
            raise OSError("Cannot create the stop signal")

    def set(self):
        _kernel.SetEvent(self._handle)

    def clear(self):
        _kernel.ResetEvent(self._handle)

    def is_set(self):
        return _kernel.WaitForSingleObject(self._handle, 0) == 0

    def wait(self, seconds):
        return _kernel.WaitForSingleObject(self._handle, int(seconds*1000)) == 0


class Hotkey:
    """Calls back when Ctrl+Alt+X is pressed in any window. armed is False if Windows refused the key."""
    def __init__(self, callback, on_open=None):
        self._callback, self._on_open = callback, on_open
        self._ready = threading.Event()
        self._registered = False
        self._thread = threading.Thread(target=self._listen, name="pdive-stop-hotkey", daemon=True)
        self._thread.start()
        self._ready.wait(3)

    @property
    def armed(self):
        return self._registered and self._thread.is_alive()

    def _listen(self):
        user = ctypes.WinDLL("user32")
        self._id = _kernel.GetCurrentThreadId()
        self._registered = bool(user.RegisterHotKey(None, 1, 0x4000 | 0x2 | 0x1, 0x58))
        self._ready.set()
        if not self._registered:
            return
        opens = bool(self._on_open and user.RegisterHotKey(None, 2, 0x4000 | 0x2 | 0x4, 0x20))
        message = wintypes.MSG()
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                self._callback() if message.wParam == 1 else self._on_open()
        user.UnregisterHotKey(None, 1)
        if opens:
            user.UnregisterHotKey(None, 2)

    def close(self):
        if self.armed:
            ctypes.WinDLL("user32").PostThreadMessageW(self._id, 0x0012, 0, 0)
            self._thread.join(2)


class EscTwice:
    """Esc pressed twice within a second stops a running goal, in any window. The key still reaches the app."""
    def __init__(self, callback, active, own=lambda: False):
        self._closed = threading.Event()

        def watch():
            state = ctypes.WinDLL("user32").GetAsyncKeyState
            last, down = 0.0, False
            while not self._closed.wait(.02 if active() else .25):
                now, pressed = time.monotonic(), bool(state(0x1B) & 0x8000)
                if pressed and not down and not own():
                    if now - last < 1 and active():
                        callback()
                        now = 0.0
                    last = now
                down = pressed
        threading.Thread(target=watch, name="pdive-esc", daemon=True).start()

    def close(self):
        self._closed.set()
