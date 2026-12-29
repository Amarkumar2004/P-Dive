"""The pets: six characters drawn with Pillow, and the small window in which one of them sits on the taskbar. Tk thread only.

What a pet does always tells the truth: it sleeps when the microphone is off, and pricks up its ears only while P-Dive listens."""
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from functools import lru_cache
import math
import tkinter as tk

from PIL import Image, ImageDraw

from desktop.ui import paint, px
from engines.overlay import style

DARK, WHITE, ROSE = "#2b2326", "#ffffff", "#f59bb0"


@dataclass(frozen=True)
class Look:
    title: str
    fur: str
    light: str                      # belly and muzzle
    ear: str
    inner: str
    collar: str
    ears: str                       # flop, point, long, round or none
    tail: str                       # curl, thin, puff, bush, dot or none


PETS = {
    "puppy": Look("Puppy", "#e2a869", "#fff3e0", "#a86a3a", "#a86a3a", "#e5484d", "flop", "curl"),
    "kitten": Look("Kitten", "#a9acbd", "#f5f5fa", "#a9acbd", "#f7b7c5", "#6a5ae0", "point", "thin"),
    "bunny": Look("Bunny", "#f7efec", "#ffffff", "#f7efec", "#f9bccb", "#3fa7d6", "long", "puff"),
    "fox": Look("Fox", "#ee8140", "#fff6ec", "#ee8140", "#5b3328", "#2f9e6e", "point", "bush"),
    "panda": Look("Panda", "#fbfbfb", "#ffffff", "#34323a", "#34323a", "#46a758", "round", "dot"),
    "penguin": Look("Penguin", "#3c4a6b", "#ffffff", "#3c4a6b", "#3c4a6b", "#f2a33a", "none", "none"),
}
# state -> (how many different pictures, ms for each)
MOVES = {"idle": (32, 110), "listen": (16, 80), "think": (18, 110), "work": (8, 90), "ask": (18, 100), "wait": (16, 140),
         "happy": (12, 60), "sleep": (24, 170), "held": (8, 80)}


class _Pen:
    """Draws in a square of 200 units, whatever the size of the picture."""
    def __init__(self, side):
        self.k = side/200
        self.image = Image.new("RGBA", (side, side))
        self.draw = ImageDraw.Draw(self.image)

    def oval(self, x, y, rx, ry, fill, turn=0, edge=None):
        """turn: degrees, clockwise."""
        k = self.k
        if not turn:
            self.draw.ellipse(((x-rx)*k, (y-ry)*k, (x+rx)*k, (y+ry)*k), fill=fill, outline=edge, width=max(1, round(1.6*k)) if edge else 0)
            return
        a, points = math.radians(turn), []
        for n in range(40):
            u, v = rx*math.cos(n*math.pi/20), ry*math.sin(n*math.pi/20)
            points.append(((x + u*math.cos(a) - v*math.sin(a))*k, (y + u*math.sin(a) + v*math.cos(a))*k))
        self.draw.polygon(points, fill=fill)

    def shape(self, points, fill):
        self.draw.polygon([(x*self.k, y*self.k) for x, y in points], fill=fill)

    def line(self, points, fill, wide):
        points, r = [(x*self.k, y*self.k) for x, y in points], wide*self.k/2
        self.draw.line(points, fill=fill, width=max(1, round(wide*self.k)), joint="curve")
        for x, y in (points[0], points[-1]):
            self.draw.ellipse((x-r, y-r, x+r, y+r), fill=fill)

    def arc(self, x, y, rx, ry, start, end, fill, wide):
        steps = [math.radians(start + (end-start)*n/14) for n in range(15)]
        self.line([(x + rx*math.cos(a), y + ry*math.sin(a)) for a in steps], fill, wide)

    def box(self, x, y, w, h, r, fill):
        k = self.k
        self.draw.rounded_rectangle((x*k, y*k, (x+w)*k, (y+h)*k), r*k, fill=fill)

    def under(self, other):
        self.image.alpha_composite(other.image)


def _tail(pen, look, wag):
    x, y = 134, 168
    if look.tail == "curl":
        pen.arc(x+4, y-18, 17, 19, 95, -40 + wag*18, look.fur, 11)
    elif look.tail == "thin":
        pen.line([(x-4, y+8), (x+16, y+6), (x+24+wag*3, y-12), (x+20+wag*8, y-34)], look.fur, 9)
    elif look.tail == "bush":
        pen.oval(x+16+wag*3, y-14, 15, 30, look.fur, 28+wag*8)
        pen.oval(x+27+wag*6, y-34, 8, 12, look.light, 28+wag*8)
    elif look.tail == "puff":
        pen.oval(x+3, y+4+wag, 11, 11, look.light, edge="#e4d6d2")
    elif look.tail == "dot":
        pen.oval(x+1, y+5, 9, 9, look.ear)


def _ears(pen, look, up, sway):
    """up: 1 pricked, 0 at rest, -1 hanging."""
    for side in (-1, 1):
        at = lambda dx: 100 + side*dx
        if look.ears == "flop":
            pen.oval(at(50 + up*4), 86 - up*13 + sway*side, 15, 29, look.ear, side*(-12 - up*26))
        elif look.ears == "point":
            tip = (at(50 + (6 if up < 0 else 0)), 27 - up*7 + (12 if up < 0 else 0) + sway*side)
            pen.shape([(at(14), 52), tip, (at(53), 82)], look.ear)
            pen.shape([(at(24), 54), (tip[0] - side*3, tip[1]+11), (at(46), 74)], look.inner)
        elif look.ears == "long":
            lean, high = side*(9 - up*5 + (28 if up < 0 else 0)), 36 - up*3 + (10 if up < 0 else 0)
            pen.oval(at(22 + (12 if up < 0 else 0)), high + sway*side, 12, 30, look.ear, lean, "#e4d6d2")
            pen.oval(at(22 + (12 if up < 0 else 0)), high + 3 + sway*side, 6, 21, look.inner, lean)
        elif look.ears == "round":
            pen.oval(at(40), 52 - up*5 + sway*side, 17, 17, look.ear)


def _eyes(pen, kind, eyes, gaze):
    for side in (-1, 1):
        x, y = 100 + side*20, 90
        if kind == "panda":
            pen.oval(x + side*2, y+2, 13, 16, "#34323a", side*28)
        ink = WHITE if kind == "panda" else DARK
        if eyes == "shut":
            pen.arc(x, y-1, 7, 5, 20, 160, ink, 3)
        elif eyes == "glad":
            pen.arc(x, y+4, 7, 8, 200, 340, ink, 3.4)
        else:
            wide = 1.14 if eyes == "wide" else 1
            if kind == "panda":
                pen.oval(x, y, 8*wide, 9*wide, WHITE)
                pen.oval(x + gaze[0], y + gaze[1], 6*wide, 7*wide, DARK)
            else:
                pen.oval(x, y, 8*wide, 10*wide, DARK)
            pen.oval(x + gaze[0] - 2.4, y + gaze[1] - 3.6, 2.9, 3.2, WHITE)
            pen.oval(x + gaze[0] + 2.6, y + gaze[1] + 3, 1.4, 1.5, WHITE)


def _head(side, kind, look, up, sway, eyes, gaze, mouth):
    pen = _Pen(side)
    if look.ears != "flop":
        _ears(pen, look, up, sway)
    rim = "#e4d6d2" if kind == "bunny" else "#dcdce2" if kind == "panda" else None
    pen.oval(100, 88, 54, 45, look.fur, edge=rim)
    if kind == "fox":
        for s in (-1, 1):
            pen.oval(100 + s*29, 107, 24, 17, look.light, s*-28)
        pen.oval(100, 108, 20, 17, look.light)
    elif kind == "penguin":
        for s in (-1, 1):
            pen.oval(100 + s*19, 93, 24, 28, look.light)
    elif kind == "kitten":
        for dx in (-12, 0, 12):
            pen.line([(100+dx, 47 + abs(dx)/6), (100+dx*.8, 57)], "#8084a0", 4)
    elif kind == "puppy":
        pen.oval(121, 85, 17, 20, "#c88a4c", 14)
    if kind in {"puppy", "kitten", "bunny"}:
        pen.oval(100, 109, 21, 15, look.light)
    if look.ears == "flop":
        _ears(pen, look, up, sway)
    for s in (-1, 1):
        pen.oval(100 + s*36, 106, 7, 4.5, "#f7a8b5")
    _eyes(pen, kind, eyes, gaze)
    if kind == "penguin":
        gap = 5*mouth
        pen.shape([(89, 102), (111, 102), (100, 112 + gap)], "#e08a1e")
        pen.shape([(88, 101), (112, 101), (100, 109 - gap/3)], "#f7ab3c")
        return pen.image
    if mouth > .2:
        pen.oval(100, 113 + 3*mouth, 7, 3 + 6*mouth, "#8c3b47")
        pen.oval(100, 116 + 5*mouth, 4.5, 1 + 3*mouth, "#f27f93")
    pen.arc(94, 109, 6, 5, 10, 150, DARK, 2.2)
    pen.arc(106, 109, 6, 5, 30, 170, DARK, 2.2)
    pen.oval(100, 103, 6 if kind in {"puppy", "panda"} else 4.5, 4.2 if kind in {"puppy", "panda"} else 3.2,
             ROSE if kind in {"bunny", "kitten"} else DARK)
    if kind in {"kitten", "bunny"}:
        for s in (-1, 1):
            for dy in (-3, 3):
                pen.line([(100 + s*30, 109 + dy/2), (100 + s*50, 107 + dy*2)], "#8c8c98", 1.3)
    return pen.image


def _cloud(pen, x, y, r=17):
    pen.oval(x-r*1.0, y+r*1.25, 3.4, 3.4, WHITE, edge="#d5d5dc")
    pen.oval(x, y, r*1.15, r, WHITE, edge="#d5d5dc")


def _extra(pen, state, n, of, level):
    turn = n/of
    if state == "listen":
        for ring in range(min(3, 1 + level)):
            for start in (-32, 148):
                pen.arc(100, 90, 68 + ring*10, 62 + ring*10, start, start+64, ("#5b8def", "#8fb3f5", "#c3d6fb")[ring], 4)
    elif state == "think":
        _cloud(pen, 166, 32, 20)
        for dot in range(3):
            pen.oval(155 + dot*11, 32 - (4 if int(turn*6) % 3 == dot else 0), 3.6, 3.6, DARK)
    elif state == "ask":
        _cloud(pen, 164, 32, 19)
        pen.arc(164, 27, 6, 6, 190, 420, "#5b8def", 4)
        pen.line([(164, 34), (164, 36)], "#5b8def", 4)
        pen.oval(164, 43, 2.6, 2.6, "#5b8def")
    elif state == "wait":
        _cloud(pen, 164, 32, 18)
        for x in (159, 169):
            pen.line([(x, 26), (x, 38)], "#7b7b82", 5)
    elif state == "sleep":
        for z in range(3):
            part = (turn + z/3) % 1
            x, y, s = 146 + part*32, 96 - part*56, 4 + part*6
            pen.line([(x-s, y-s), (x+s, y-s), (x-s, y+s), (x+s, y+s)], "#8f97ad", 2.6)
    elif state == "happy":
        for at, (x, y) in enumerate(((28, 60), (172, 52), (160, 104))):
            part = (turn + at/3) % 1
            y, s = y - part*26, 7*math.sin(math.pi*part)
            if s > 1.5:
                pen.oval(x-s*.5, y, s*.62, s*.62, "#f0566f")
                pen.oval(x+s*.5, y, s*.62, s*.62, "#f0566f")
                pen.shape([(x-s*1.02, y+s*.28), (x+s*1.02, y+s*.28), (x, y+s*1.4)], "#f0566f")


@lru_cache(260)
def picture(kind, state, n, side, level=0):
    """One picture of a pet as RGBA, side by side pixels."""
    look, (of, _) = PETS[kind], MOVES[state]
    big = min(side*2, 640)
    wave = math.sin(2*math.pi*n/of)
    up = {"listen": 1, "ask": .6, "happy": .5, "sleep": -1, "held": -.6}.get(state, 0)
    sway = {"idle": .8, "listen": 1.4, "happy": 3}.get(state, 0)*wave
    eyes = {"listen": "wide", "happy": "glad", "sleep": "shut", "held": "wide"}.get(state, "shut" if state in {"idle", "think", "wait"} and n in {0, 1} else "open")
    gaze = {"think": (2.5, -3), "work": (0, 3), "ask": (0, -2)}.get(state, (2*wave, 0) if state == "idle" else (0, 0))
    mouth = {"happy": 1, "listen": .3 + .15*level, "held": .7}.get(state, 0)
    tilt = {"listen": 5*wave, "ask": 9, "think": -5, "idle": 1.6*wave}.get(state, 0)
    lift = -abs(wave)*13 if state == "happy" else 0
    drop = 30 + wave*1.5 if state == "sleep" else wave*1.2 + (3 if state == "work" else 0)
    wag = {"idle": wave, "listen": wave*1.6, "happy": math.sin(4*math.pi*n/of)*2, "work": wave*.6}.get(state, 0)
    pen, foot = _Pen(big), "#f2a33a" if kind == "penguin" else look.ear if kind == "panda" else look.light if kind == "fox" else look.fur
    dark_arms = kind == "panda"
    if state != "held":
        pen.oval(100, 192, 46 + lift*.8, 5, (30, 25, 35, 46))
    _tail(pen, look, wag)
    rim = "#e4d6d2" if kind == "bunny" else "#dcdce2" if kind == "panda" else None
    low = state == "sleep"
    pen.oval(100, (162 if low else 150) + lift, 48 if low else 36, 28 if low else 38, look.fur, edge=rim)
    pen.oval(100, (166 if low else 156) + lift, 32 if low else 23, 20 if low else 28, look.light)
    hang = 6 + 3*wave if state == "held" else 0
    for s in (-1, 1):
        pen.oval(100 + s*(34 if low else 21), 183 + lift + hang*(1 if s > 0 else .6), 15, 9, foot, edge=rim)
    if not low:
        pen.box(73, 129 + lift, 54, 12, 5, look.collar)
        pen.oval(100, 144 + lift, 6, 6, "#f6c945")
    arm = look.ear if dark_arms or kind == "penguin" else "#5b3328" if kind == "fox" else look.fur
    if state == "work":
        pen.box(62, 146, 76, 40, 5, "#3b3d47")
        pen.box(66, 150, 68, 32, 3, "#565966")
        pen.oval(100, 166, 6, 6, "#e9e9ef")
        pen.box(54, 183, 92, 7, 3, "#9a9daa")
        for s in (-1, 1):
            pen.oval(100 + s*35, 179 - (6 if (n//2 % 2 == 0) == (s > 0) else 0), 10, 7, arm, edge=rim)
    elif not low:
        raised = {"happy": 26, "held": 20}.get(state, 0)
        for s in (-1, 1):
            pen.oval(100 + s*(38 if raised else 33), 158 - raised + lift, 8, 16, arm, s*(-130 if raised else -14))
    head = _head(big, kind, look, up, sway, eyes, gaze, mouth)
    if tilt:
        head = head.rotate(-tilt, Image.Resampling.BICUBIC, center=(big/2, big*.6))
    moved = Image.new("RGBA", head.size)
    moved.paste(head, (0, round((lift + drop + 1)*pen.k)))
    pen.image.alpha_composite(moved)
    _extra(pen, state, n, of, level)
    return pen.image.resize((side, side), Image.Resampling.LANCZOS)


class _Screen(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def floor(x, y):
    """Left, top, right and bottom of the free part of the screen at this place. The taskbar is below it."""
    user, info = ctypes.windll.user32, _Screen(size=ctypes.sizeof(_Screen))
    user.MonitorFromPoint.argtypes, user.MonitorFromPoint.restype = [wintypes.POINT, wintypes.DWORD], ctypes.c_void_p
    user.GetMonitorInfoW(ctypes.c_void_p(user.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)), ctypes.byref(info))
    return info.work.left, info.work.top, info.work.right, info.work.bottom


class Pet:
    """The pet on the taskbar. on_click(), on_double(), on_menu(x, y), on_moved(x)."""
    SIDE = 132                              # pixels at 100% scale

    def __init__(self, root, kind, *, on_click, on_double, on_menu, on_moved, at=None):
        self._click, self._double, self._menu, self._moved = on_click, on_double, on_menu, on_moved
        self.kind, self.state, self.shown, self.side = kind, "sleep", False, px(root, self.SIDE)
        self._level, self._n, self._beat, self._glad, self._from, self._wait, self._last = 0.0, 0, None, 0, None, None, None
        self.window = top = tk.Toplevel(root)
        top.withdraw()
        top.title("P-Dive pet")
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        left, _, right, bottom = floor(0, 0)
        self.x = at if at is not None else right - self.side - px(root, 40)
        self.y, self._speed = bottom, 0.0
        for event, run in (("<Button-1>", self._press), ("<B1-Motion>", self._drag), ("<ButtonRelease-1>", self._release),
                           ("<Double-Button-1>", self._twice), ("<Button-3>", lambda e: self._menu(e.x_root, e.y_root))):
            top.bind(event, run)

    def box(self):
        """Where it is once it has landed."""
        return self.x, self._ground()[2], self.side, self.side

    def _ground(self):
        left, top, right, bottom = floor(self.x + self.side//2, min(self.y + self.side//2, self.y))
        return left, right - self.side, bottom - self.side + round(self.side*.02)

    def show(self):
        if self.shown:
            return
        self.shown, self._last = True, None
        low, high, ground = self._ground()
        self.x, self.y, self._speed = min(max(self.x, low), high), ground - self.side, 0.0       # it hops in
        self.window.deiconify()
        self.window.update_idletasks()
        self._reach()
        # The moving pet must not be in the pictures of the screen, or each of its moves would send a new one.
        user = ctypes.windll.user32
        user.GetAncestor.restype = ctypes.c_void_p
        self.hidden_from_pictures = bool(user.SetWindowDisplayAffinity(ctypes.c_void_p(user.GetAncestor(ctypes.c_void_p(self.window.winfo_id()), 2)), 0x11))
        self._tick()

    def hide(self):
        self.shown = False
        for timer in (self._beat, self._wait):
            if timer:
                self.window.after_cancel(timer)
        self._beat = self._wait = self._from = None
        self.window.withdraw()

    def become(self, kind):
        self.kind, self._last = kind, None

    def act(self, state):
        """A state of MOVES. While it works, clicks go through it to what lies below."""
        if state != self.state:
            self.state, self._n = state, 0
            if self.shown:
                self._reach()

    def _reach(self):
        style(self.window, through=self.state in {"work", "think"})

    def cheer(self, beats=30):
        self._glad = beats

    def feed(self, level):
        self._level = max(self._level, level)

    def _tick(self):
        falling = False
        if self._from is None:
            low, high, ground = self._ground()
            if self.y < ground:
                self._speed += self.side*.012
                self.y, falling = min(ground, self.y + round(self._speed)), True
            elif self._speed > self.side*.05:       # it bounces once or twice
                self._speed, self.y, falling = -self._speed*.32, ground - 1, True
            else:
                self.y, self._speed = ground, 0.0
        state = "held" if self._from and self._from[2] or falling else "happy" if self._glad else self.state
        self._glad = max(0, self._glad - 1)
        self._level *= .7
        of, pause = MOVES[state]
        self._n = (self._n + 1) % of
        self._draw(state)
        self._beat = self.window.after(16 if falling else pause, self._tick)

    def _draw(self, state):
        level = min(2, int(self._level*6)) if state == "listen" else 0
        now = self.kind, state, self._n, level, self.x, self.y
        if now != self._last:
            self._last = now
            paint(self.window, picture(self.kind, state, self._n % MOVES[state][0], self.side, level), self.x, self.y)

    # Hands

    def _press(self, event):
        self._from = [event.x_root - self.x, event.y_root - self.y, False, event.x_root, event.y_root]

    def _drag(self, event):
        if self._from is None:
            return
        if self._from[2] or abs(event.x_root - self._from[3]) + abs(event.y_root - self._from[4]) > px(self.window, 6):
            self._from[2] = True
            self.x, self.y = event.x_root - self._from[0], event.y_root - self._from[1]
            self._draw("held")

    def _release(self, _):
        moved, self._from, self._speed = self._from and self._from[2], None, 0.0
        if moved:
            low, high, _ = self._ground()
            self.x = min(max(self.x, low), high)
            self._moved(self.x)
        elif moved is False and self._wait is None:         # a second click within this time means something else
            self._wait = self.window.after(260, self._once)

    def _once(self):
        self._wait = None
        self._click()

    def _twice(self, _):
        if self._wait:
            self.window.after_cancel(self._wait)
        self._wait, self._from = None, None
        self._double()
