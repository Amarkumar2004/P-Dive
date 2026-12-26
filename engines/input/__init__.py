"""Read one chosen window and send single, re-checked inputs to it. Everything stays on this PC."""
import base64
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import os
import time

from engines import native
from core.contracts import Observation
from engines.screen import Rect
from engines.vision.observe import observe, observe_window


class ObserveError(Exception):
    """Holds a fixed reason code."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Window:
    title: str = field(repr=False)      # shown in the window list only
    identity: tuple[int, int, str]      # handle, process id, process start time

    @property
    def token(self):
        return ":".join(map(str, self.identity))

    @property
    def request(self):
        return dict(zip(("hwnd", "pid", "start"), self.identity))


@dataclass(frozen=True)
class View:
    """What one look at a window gave: its controls and, if asked for, its picture."""
    window: Window
    observation: Observation
    picture: bytes | None = field(default=None, repr=False)

    def point(self, x, y):
        """Screen pixels for a point on the picture's 0 to 1000 grid."""
        left, top, w, h = self.observation.bounds
        return left + min(w-1, x*w//1000), top + min(h-1, y*h//1000)


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]


def idle_seconds():
    """Time since the mouse or keyboard was last used."""
    info = _LastInput(ctypes.sizeof(_LastInput), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return ((ctypes.windll.kernel32.GetTickCount() - info.time) & 0xffffffff)/1000


def _patch(picture, at, bounds):
    import cv2
    import numpy as np
    image = cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR)
    h, w = image.shape[:2]
    x, y = (at[0]-bounds[0])*w//bounds[2], (at[1]-bounds[1])*h//bounds[3]
    return image[max(0, y-20):y+20, max(0, x-28):x+28].astype("int16")


def read_pixels(box):
    """OCR for windows that expose no controls. The frame stays in memory."""
    from mss import MSS
    from engines.screen import capture, monitors
    with MSS() as source:
        parts = [part for screen in monitors(source) if (part := screen.intersection(Rect(*box)))]
        if not parts:
            raise ObserveError("window_gone")
        return capture(source, max(parts, key=lambda r: r.w*r.h))


class Desktop:
    def __init__(self, *, run=native.run, grab=read_pixels, reader=None, clock=time.monotonic):
        self._run, self._grab, self._reader, self._clock = run, grab, reader, clock
        self.run = run                      # for steps that need no window
        self._names = {}

    def windows(self, command="windows"):
        """Visible windows, front to back, without P-Dive itself."""
        reply = self._run(command)
        return [Window(w["title"], (w["window"]["hwnd"], w["window"]["pid"], w["window"]["start"]))
                for w in reply.get("windows", ()) if w["window"]["pid"] != os.getpid()]

    def minimized(self):
        """Windows that are open but minimized. bring() unfolds them."""
        return self.windows("minimized")

    def rows(self):
        """Everything visible, from top to bottom, and what is off limits. For masking the screen video."""
        return self._run("screen").get("windows", ())

    def observe(self, window):
        captured = self._clock()
        reply = self._run("snapshot", {"window": window.request})
        if reply["code"] != "ok":
            raise ObserveError("window_gone" if reply["code"] == "gone" else "window_unreadable")
        self._names = {tuple(row["id"]): row["name"] for row in reply["rows"]}
        # Title bar buttons alone mean the app draws its own controls.
        if any(row["box"][1] - reply["box"][1] > 48 for row in reply["rows"]):
            return observe_window(reply, window.token, captured)
        if not reply["uncovered"]:
            raise ObserveError("window_covered")
        if self._reader is None:
            from engines.ocr import Reader
            self._reader = Reader()
        from engines.vision import analyze
        return observe(analyze(self._grab(reply["box"]), self._reader), window.token)

    PICTURE = 1280                      # longest side sent to a model

    def look(self, window, picture=False):
        """Read a window for the model. Password fields, terminals and password managers are never included."""
        captured = self._clock()
        reply = self._run("snapshot", {"window": window.request, "guard": True,
                                       **({"picture": self.PICTURE} if picture else {})}, timeout=15)
        if reply["code"] != "ok":
            raise ObserveError({"gone": "window_gone", "blocked": "window_blocked"}.get(reply["code"], "window_unreadable"))
        self._names = {tuple(row["id"]): row["name"] for row in reply["rows"]}
        shot = reply.get("picture")
        return View(window, observe_window(reply, window.token, captured), base64.b64decode(shot) if shot else None)

    def under(self, window, point=None):
        """Name and type of what is at a point, or of what has the keyboard focus. None if unknown."""
        reply = self._run("under", {"window": window.request, "guard": True, **({"point": list(point)} if point else {})})
        return reply if reply["code"] == "ok" else None

    def unchanged(self, view, at):
        """Does the window still look the same around this point as in the picture the model saw?"""
        if view.picture is None:
            return False
        reply = self._run("picture", {"window": view.window.request, "guard": True, "picture": self.PICTURE})
        if reply["code"] != "ok" or not reply.get("picture") or tuple(reply["box"]) != view.observation.bounds:
            return False
        old = _patch(view.picture, at, view.observation.bounds)
        new = _patch(base64.b64decode(reply["picture"]), at, view.observation.bounds)
        return old.shape == new.shape and old.size > 0 and float(abs(old - new).mean()) < 10

    @staticmethod
    def same(old, new):
        """Did nothing visible change between two looks at a window?"""
        rows = lambda view: [(t.role, t.label, t.box, t.enabled) for t in view.observation.targets]
        if old is None or new is None or old.window.token != new.window.token or rows(old) != rows(new):
            return False
        if old.picture is None or new.picture is None or old.picture == new.picture:
            return True
        import cv2
        import numpy as np
        a, b = (cv2.imdecode(np.frombuffer(v.picture, np.uint8), cv2.IMREAD_GRAYSCALE).astype("int16") for v in (old, new))
        return a.shape == b.shape and int((abs(a - b) > 40).sum()) < 60      # a blinking cursor is less than this

    def bring(self, window, stop):
        """Put a window in front once the user's hands are off the mouse and keyboard."""
        return self._run("focus", {"window": window.request, "guard": True, "stop": stop.name})

    def do(self, window, stop, action, target=None, **more):
        """One input for the acting loop. The helper checks the window, control and user again first."""
        if target is not None:
            more = {"id": list(target.native), "type": target.role, "box": list(target.box),
                    "name": self._names.get(target.native, target.label), **more}
        return self._run("act", {"window": window.request, "guard": True, "stop": stop.name, "action": action, **more},
                         timeout=12 + len(more.get("text", ""))*.05)

    def focus(self, window):
        """Allowed only while P-Dive is in front, for example just after the user clicked Approve."""
        ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(window.identity[0]))
        time.sleep(.15)

    def act(self, window, target, stop, text=None):
        action = "type" if text is not None else "invoke" if target.native else "point"
        return self._run("act", {
            "window": window.request, "action": action, "id": list(target.native), "type": target.role,
            "name": self._names.get(target.native, target.label), "box": list(target.box),
            "text": text, "stop": stop.name}, timeout=10 + len(text or "")*.05)

    def audio(self):
        return self._run("audio")

    def unmute(self, stop):
        return self._run("unmute", {"stop": stop.name})
