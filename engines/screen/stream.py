"""The whole screen as a slow live video for Gemini Live. Private windows are painted black before a frame leaves this PC."""
import threading
import time

import cv2
import numpy as np

from engines.screen import Rect, capture, monitors
from engines.security.risk import private

EDGE = 9                                        # rounded corners of a window show what is behind it
LONGEST, EVERY, REFRESH = 1280, 1.0, 15.0       # Gemini Live reads one frame a second
GLANCE = .12                                    # seconds between two looks for a change


def hidden(rows, bounds):
    """Which pixels must not be seen: terminals, password managers, and windows whose title looks private.

    rows go from top to bottom. A solid window in front of a private one stays visible."""
    mask = np.zeros((bounds.h, bounds.w), bool)

    def paint(box, value):
        part = bounds.intersection(Rect(*box)) if box[2] > 0 and box[3] > 0 else None
        if part:
            x, y = part.x - bounds.x, part.y - bounds.y
            mask[y:y+part.h, x:x+part.w] = value
    for r in reversed(rows):
        if r.get("blocked") or private(r["title"]):
            paint(r["box"], True)
        elif r.get("solid"):
            x, y, w, h = r["solid"]
            paint((x+EDGE, y+EDGE, w-2*EDGE, h-2*EDGE), False)
    return mask


def frame(windows, grab):
    """One masked frame. The windows are listed before and after, in case one opens in between."""
    rows = windows()
    front = next((r["box"] for r in rows if r["solid"] and r["title"]), None)
    shot = grab(front)
    image = shot.pixels.copy()
    image[hidden(rows, shot.bounds) | hidden(windows(), shot.bounds)] = 0
    scale = min(1, LONGEST/max(image.shape[:2]))
    return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image


def caption(image):
    """Say on the picture itself what it is. Without this the model takes click positions from it."""
    strip = np.zeros((26, image.shape[1], 3), np.uint8)
    cv2.putText(strip, "WHOLE SCREEN - only for looking. Never use x,y from this picture.", (8, 19), cv2.FONT_HERSHEY_SIMPLEX, .55,
                (0, 255, 255), 1, cv2.LINE_AA)
    return np.vstack((strip, image))


def ruler(jpeg):
    """The numbers 0 to 1000 along the top and left edge of a window's picture, so that places are read off, not guessed."""
    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return jpeg
    h, w = image.shape[:2]

    def mark(text, x, y):
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, .4, 1)
        x, y = min(max(x, 0), w-tw-2), min(max(y, th+2), h-2)
        cv2.rectangle(image, (x-1, y-th-2), (x+tw+1, y+2), (0, 0, 0), -1)
        cv2.putText(image, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, .4, (0, 255, 255), 1, cv2.LINE_AA)
    for n in range(100, 1000, 100):
        x, y = w*n//1000, h*n//1000
        cv2.line(image, (x, 0), (x, 5), (0, 0, 255), 2)
        cv2.line(image, (0, y), (5, y), (0, 0, 255), 2)
        mark(f"x{n}", x-14, 18)
        mark(f"y{n}", 8, y+4)
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return data.tobytes() if ok else jpeg


def changed(old, new, least=80):
    if old is None or old.shape != new.shape:
        return True
    return int((np.abs(old.astype("int16") - new.astype("int16")).max(axis=2) > 24).sum()) > least


class ScreenStream:
    """put(jpeg) for every new picture of the screen, at most one a second, until stop is set.

    Google takes one a second. So P-Dive looks many times a second, on this PC only, and sends as soon as something changed."""
    def __init__(self, put, windows, stop, busy=lambda: False, every=EVERY, glance=GLANCE):
        self._put, self._windows, self._stop, self._busy, self._every = put, windows, stop, busy, every
        self._glance = min(glance, every)
        self._thread = threading.Thread(target=self._run, name="pdive-screen", daemon=True)

    def start(self):
        self._thread.start()

    def _run(self):
        from mss import MSS
        last, sent, checked, seen, place = None, 0.0, 0.0, None, None
        with MSS() as source:
            screens = monitors(source)

            def grab(front):
                box = Rect(*front) if front else screens[0]
                overlap = lambda s: (lambda part: part.w*part.h if part else 0)(s.intersection(box))
                nonlocal place
                place = max(screens, key=overlap)
                return capture(source, place)
            while not self._stop.wait(self._glance):
                now = time.monotonic()
                if self._busy() or now - sent < self._every:
                    continue
                try:
                    if place and now - checked < self._every:
                        glance = capture(source, place).pixels[::6, ::6].copy()     # never leaves this PC
                        if seen is not None and seen.shape == glance.shape and not changed(seen, glance, 12):
                            continue
                        seen = glance
                    checked = now
                    image = frame(self._windows, grab)
                except Exception:           # the display is locked or changing
                    continue
                now = time.monotonic()
                if changed(last, image) or now - sent > REFRESH:
                    ok, data = cv2.imencode(".jpg", caption(image), [cv2.IMWRITE_JPEG_QUALITY, 65])
                    if ok:
                        self._put(data.tobytes())
                        last, sent = image, now
