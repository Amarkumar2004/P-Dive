"""Frames are BGR arrays. Rectangles use physical pixels and exclusive right/bottom."""
from dataclasses import dataclass
import time
import cv2
import numpy as np


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    def __post_init__(self):
        if self.w <= 0 or self.h <= 0:
            raise ValueError("Empty rectangle")

    def intersection(self, other):
        x, y = max(self.x, other.x), max(self.y, other.y)
        w = min(self.x + self.w, other.x + other.w) - x
        h = min(self.y + self.h, other.y + other.h) - y
        return Rect(x, y, w, h) if w > 0 and h > 0 else None

    def point(self, x, y, width, height):
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Point outside image")
        return self.x + int(x * self.w / width), self.y + int(y * self.h / height)

    def map_box(self, box, width, height):
        clipped = Rect(0, 0, width, height).intersection(box)
        if not clipped:
            raise ValueError("Box outside image")
        x, y = self.point(clipped.x, clipped.y, width, height)
        right = self.x + ((clipped.x + clipped.w) * self.w + width - 1) // width
        bottom = self.y + ((clipped.y + clipped.h) * self.h + height - 1) // height
        return Rect(x, y, right-x, bottom-y)


@dataclass(frozen=True, eq=False)
class Frame:
    bounds: Rect
    pixels: np.ndarray
    captured: float

    def __post_init__(self):
        if self.pixels.shape != (self.bounds.h, self.bounds.w, 3) or self.pixels.dtype != np.uint8:
            raise ValueError("Capture dimensions changed")
        self.pixels.flags.writeable = False


def monitors(source):
    return [Rect(m["left"], m["top"], m["width"], m["height"]) for m in source.monitors[1:]]


def available():
    from mss import MSS
    with MSS() as source:
        return monitors(source)


def capture(source, region, exclude=None):
    shot = source.grab(dict(left=region.x, top=region.y, width=region.w, height=region.h))
    image = cv2.cvtColor(np.asarray(shot), cv2.COLOR_BGRA2BGR)
    hidden = region.intersection(exclude) if exclude else None
    if hidden:
        x, y = hidden.x-region.x, hidden.y-region.y
        image[y:y+hidden.h, x:x+hidden.w] = (39, 32, 25)
    return Frame(region, image, time.monotonic())


def sample():
    """Reproducible mock interface. Never opens a display or reads a file."""
    bgr = np.full((520, 880, 3), (246, 246, 240), np.uint8)
    cv2.rectangle(bgr, (0, 0), (879, 92), (59, 44, 25), -1)
    def label(text, x, y, size=0.9, color=(58, 44, 24)):
        cv2.putText(bgr, text, (x,y), cv2.FONT_HERSHEY_SIMPLEX, size, color, 2, cv2.LINE_AA)
    white = (255,255,255)
    label("Sound settings", 48, 59, 1.1, white)
    label("Input device", 50, 170)
    cv2.rectangle(bgr, (50, 202), (820, 282), white, -1)
    cv2.rectangle(bgr, (50, 202), (820, 282), (122,112,95), 2)
    label("USB Microphone", 76, 253)
    cv2.rectangle(bgr, (50, 352), (305, 438), (130, 89, 27), -1)
    label("TEST", 129, 407, 1.05, white)
    return Frame(Rect(0,0,880,520), bgr, time.monotonic())
