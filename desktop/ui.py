"""The look of P-Dive: rounded buttons, switches, fields and chat bubbles, drawn with Pillow. Tk thread only."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import tkinter as tk
from tkinter import font as fonts, ttk

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

ICON = Path(__file__).with_name("p-dive.ico")
FONT = "Segoe UI"               # Windows itself adds Hindi letters from Nirmala UI
# Only snow white, white, greys and black.
BG, PANEL, SOFT, LINE = "#fafafa", "#ffffff", "#ededef", "#dcdce0"
INK, WARN, MUTED, FAINT = "#141414", "#3f3f44", "#7b7b82", "#b9b9bf"
STRONG = "#141414"              # the main buttons
MIC, STOP, GEAR, SEND, GROW, SMALL, BACK, CLOSE = "\ue720", "\ue71a", "\ue713", "\ue724", "\ue740", "\ue73f", "\ue72b", "\ue8bb"


def px(widget, n):
    """Pixels for a size drawn at 100% scale."""
    return max(1, round(n*widget.winfo_fpixels("1i")/96))


def icons(widget):
    names = fonts.families(widget)
    return next((n for n in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if n in names), "Segoe UI Symbol")


def mix(a, b, part):
    a, b = (tuple(int(c[i:i+2], 16) for i in (1, 3, 5)) for c in (a, b))
    return "#%02x%02x%02x" % tuple(round(x+(y-x)*part) for x, y in zip(a, b))


def rounded(widget, w, h, radius, fill, edge=None):
    image = Image.new("RGBA", (w*3, h*3), (edge or fill) + "00")      # the same colour outside, or the rim turns grey
    ImageDraw.Draw(image).rounded_rectangle((1, 1, w*3-2, h*3-2), min(radius, h//2)*3, fill=fill, outline=edge, width=3 if edge else 0)
    return ImageTk.PhotoImage(image.resize((w, h), Image.Resampling.LANCZOS), master=widget)


def ink_on(color):
    r, g, b = (int(color[i:i+2], 16) for i in (1, 3, 5))
    return INK if r*299 + g*587 + b*114 > 125000 else PANEL


def title_bar(window):
    """A title bar in the colour of the window, and round corners, where Windows 11 offers them."""
    window.update_idletasks()
    user = ctypes.windll.user32
    user.GetAncestor.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(user.GetAncestor(ctypes.c_void_p(window.winfo_id()), 2) or window.winfo_id())
    for attribute, value in ((20, 0), (33, 2), (35, 0xfafafa), (36, 0x141414)):
        ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, attribute, ctypes.byref(ctypes.c_int(value)), 4)


def app_icon(root):
    """For every window of P-Dive. The picture comes from tools/make_icon.py."""
    root.iconbitmap(default=str(ICON))


class Chip(tk.Label):
    """A rounded button. wide: as broad as its parent."""
    def __init__(self, parent, text, command, color=SOFT, *, icon=False, size=10, wide=False, pad=14, radius=17):
        self._radius = radius
        self.command, self.color, self.wide = command, color, wide
        self.face = fonts.Font(parent, family=icons(parent) if icon else FONT, size=size, weight="normal" if icon else "bold")
        self._pad = pad
        super().__init__(parent, text=text, font=self.face, bg=parent["bg"], bd=0, padx=0, pady=0, compound="center", cursor="hand2")
        self.over = False
        self._draw()
        self.bind("<Enter>", lambda _: self._hover(True))
        self.bind("<Leave>", lambda _: self._hover(False))
        self.bind("<ButtonRelease-1>", self._release)
        if wide:
            self.bind("<Configure>", lambda e: self._draw(e.width))

    def _draw(self, width=None):
        w = width or max(self.face.measure(self["text"]) + 2*px(self, self._pad), px(self, 34))
        h = px(self, 40 if self.wide else 34)
        key = w, h, self.color, self.over
        if key != getattr(self, "_drawn", None):
            self._drawn = key
            self._image = rounded(self, w, h, px(self, self._radius), mix(self.color, "#808080", .18) if self.over else self.color,
                                  LINE if self.color == PANEL else None)
            super().configure(image=self._image, fg=ink_on(self.color))

    def _hover(self, on):
        self.over = on
        self._draw(self._drawn[0] if self.wide else None)

    def _release(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.invoke()

    def invoke(self):
        return self.command()

    def show(self, text=None, color=None):
        if text is not None:
            super().configure(text=text)
        self.color = color or self.color
        self._draw(self._drawn[0] if self.wide else None)


class Orb(tk.Canvas):
    """The round microphone button. off: a microphone. listen: bars that follow the voice, with a ring that grows with it.
    busy: swinging bars. wait: four dots."""
    RINGS = 6

    def __init__(self, parent, command, size=44):
        side = self._side = px(parent, size)
        super().__init__(parent, width=side, height=side, bg=parent["bg"], highlightthickness=0, bd=0, cursor="hand2")
        inner = round(side*.76)
        self._faces = {color: self._disc(inner, color) for color in (STRONG, mix(STRONG, "#808080", .35))}
        self._rings = [None, *(self._disc(round(inner + (side-inner)*n/self.RINGS), mix(BG, FAINT, .75)) for n in range(1, self.RINGS+1))]
        half = side//2
        self._ring = self.create_image(half, half)
        self._face = self.create_image(half, half, image=self._faces[STRONG])
        self._glyph = self.create_text(half, half, text=MIC, fill=PANEL, font=(icons(parent), max(9, round(size*.3))))
        wide, gap = max(2, round(side*.055)), side*.115
        self._bars = [self.create_line(half + (n-1.5)*gap, half, half + (n-1.5)*gap, half, width=wide, capstyle="round", fill=PANEL)
                      for n in range(4)]
        self._levels, self._mode, self._beat, self._turn, self._glow = [0.0]*4, "", None, 0, 0.0
        self.bind("<Enter>", lambda _: self.itemconfigure(self._face, image=[*self._faces.values()][1]))
        self.bind("<Leave>", lambda _: self.itemconfigure(self._face, image=self._faces[STRONG]))
        self.bind("<ButtonRelease-1>", lambda _: command())
        self.mode("off")

    def _disc(self, side, color):
        image = Image.new("RGBA", (side*4, side*4))
        ImageDraw.Draw(image).ellipse((2, 2, side*4-3, side*4-3), fill=color)
        return ImageTk.PhotoImage(image.resize((side, side), Image.Resampling.LANCZOS), master=self)

    def _draw(self, sizes):
        half = self._side/2
        for bar, size in zip(self._bars, sizes):
            x, reach = self.coords(bar)[0], max(.5, min(1, size)*self._side*.22)
            self.coords(bar, x, half - reach, x, half + reach)

    def mode(self, name):
        """off, listen, busy or wait."""
        if name == self._mode:
            return
        self._mode = name
        if self._beat:
            self.after_cancel(self._beat)
            self._beat = None
        self.itemconfigure(self._glyph, state="normal" if name == "off" else "hidden")
        for bar in self._bars:
            self.itemconfigure(bar, state="hidden" if name == "off" else "normal")
        self._levels, self._glow = [0.0]*4, 0.0
        self._draw(self._levels)
        self.itemconfigure(self._ring, image="")
        if name in {"busy", "listen"}:
            self._tick()

    def _tick(self):
        self._turn += 1
        if self._mode == "busy":
            self._draw([.2 + .7*abs(((self._turn + 3*n) % 12)/6 - 1) for n in range(4)])
        else:
            self._glow *= .82
            n = min(self.RINGS, round(self._glow*self.RINGS*1.6))
            self.itemconfigure(self._ring, image=self._rings[n] or "")
        self._beat = self.after(80, self._tick)

    def feed(self, level):
        if self._mode == "listen":
            self._glow = max(self._glow, level)
            self._levels = [*self._levels[1:], max(level, self._levels[-1]*.45)]
            self._draw([min(1, v*1.8) for v in self._levels])


def paint(window, image, x, y):
    """Show a picture with soft edges as the whole window, at this place. Where it is empty, clicks go through."""
    user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    for call in (user.GetAncestor, gdi.CreateCompatibleDC, gdi.CreateDIBSection, gdi.SelectObject):
        call.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(user.GetAncestor(ctypes.c_void_p(window.winfo_id()), 2) or window.winfo_id())
    r, g, b, a = image.split()
    r, g, b = (ImageChops.multiply(c, a) for c in (r, g, b))
    pixels = Image.merge("RGBA", (b, g, r, a)).tobytes()
    wide, high = image.size
    header = (ctypes.c_uint32*10)(40, wide, (-high) & 0xffffffff, 1 | 32 << 16)
    bits, memory = ctypes.c_void_p(), ctypes.c_void_p(gdi.CreateCompatibleDC(None))
    bitmap = ctypes.c_void_p(gdi.CreateDIBSection(memory, header, 0, ctypes.byref(bits), None, 0))
    ctypes.memmove(bits, pixels, len(pixels))
    old = ctypes.c_void_p(gdi.SelectObject(memory, bitmap))
    at, size, zero = wintypes.POINT(x, y), wintypes.SIZE(wide, high), wintypes.POINT(0, 0)
    blend = (ctypes.c_ubyte*4)(0, 0, 255, 1)
    user.UpdateLayeredWindow(handle, None, ctypes.byref(at), ctypes.byref(size), memory, ctypes.byref(zero), 0, blend, 2)
    gdi.SelectObject(memory, old)
    gdi.DeleteObject(bitmap)
    gdi.DeleteDC(memory)


class Backdrop:
    """A soft shadow and smooth round corners behind a window without a frame. Tk alone can only cut them jagged."""
    MARGIN = 22

    def __init__(self, owner, radius):
        self.tail = None                    # where the point of a speech bubble is, from the left
        from engines.overlay import style
        self.owner, self.radius, self.margin, self._size = owner, px(owner, radius), px(owner, self.MARGIN), None
        self.window = tk.Toplevel(owner)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.update_idletasks()
        self._style = lambda: style(self.window)

    @staticmethod
    def _handle(window):
        user = ctypes.windll.user32
        user.GetAncestor.restype = ctypes.c_void_p
        return ctypes.c_void_p(user.GetAncestor(ctypes.c_void_p(window.winfo_id()), 2) or window.winfo_id())

    def _picture(self, w, h):
        m, radius = self.margin, self.radius
        shape = Image.new("L", ((w+2*m)*2, (h+2*m)*2))
        ImageDraw.Draw(shape).rounded_rectangle((m*2, m*2, (m+w)*2-1, (m+h)*2-1), radius*2, fill=255)
        inside = Image.new("L", shape.size)
        ImageDraw.Draw(inside).rounded_rectangle((m*2+2, m*2+2, (m+w)*2-3, (m+h)*2-3), radius*2-2, fill=255)
        if self.tail is not None:
            x, half = min(max(self.tail, radius + m//2), w - radius - m//2) + m, m//2
            for layer, less in ((shape, 0), (inside, 2)):
                ImageDraw.Draw(layer).polygon([((x-half)*2 + less, (m+h)*2 - 4 - less), ((x+half)*2 - less, (m+h)*2 - 4 - less),
                                               (x*2, (m+h+half)*2 - 2*less)], fill=255)
        size = (w+2*m, h+2*m)
        shape, inside = (x.resize(size, Image.Resampling.LANCZOS) for x in (shape, inside))
        shadow = ImageChops.offset(shape, 0, m//4).filter(ImageFilter.GaussianBlur(m/3)).point(lambda v: v*30//100)
        image = Image.composite(Image.new("RGBA", size, BG), Image.new("RGBA", size, LINE), inside)
        image.putalpha(shape)
        under = Image.new("RGBA", size, "#000000")
        under.putalpha(shadow)
        return Image.alpha_composite(under, image)

    def place(self, x, y, w, h):
        user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
        gdi.CreateRoundRectRgn.restype = ctypes.c_void_p
        back, front, m = self._handle(self.window), self._handle(self.owner), self.margin
        if self._size != (w, h, self.tail):
            self._size = w, h, self.tail
            self.window.deiconify()
            self._style()
            paint(self.window, self._picture(w, h), x-m, y-m)
            # The window itself ends just inside the drawn edge, so its jagged corners fall on the same colour.
            region = ctypes.c_void_p(gdi.CreateRoundRectRgn(2, 2, w-1, h-1, self.radius*2-4, self.radius*2-4))
            user.SetWindowRgn(front, region, True)
        user.SetWindowPos(back, front, x-m, y-m, 0, 0, 0x1 | 0x10 | 0x40)      # right behind it, not activated

    def hide(self):
        self.window.withdraw()
        self._size = None


class Switch(tk.Label):
    def __init__(self, parent, variable, command=None):
        super().__init__(parent, bg=parent["bg"], bd=0, cursor="hand2", takefocus=1)
        self.variable, self.command = variable, command
        w, h = px(self, 40), px(self, 22)
        self._faces = {}
        for on in (False, True):
            image = Image.new("RGBA", (w*3, h*3))
            draw = ImageDraw.Draw(image)
            draw.rounded_rectangle((0, 0, w*3-1, h*3-1), h*3//2, fill=STRONG if on else FAINT)
            left = (w-h)*3 if on else 0
            draw.ellipse((left+9, 9, left+h*3-10, h*3-10), fill=PANEL)
            self._faces[on] = ImageTk.PhotoImage(image.resize((w, h), Image.Resampling.LANCZOS), master=self)
        variable.trace_add("write", lambda *_: self.winfo_exists() and self._draw())
        for event in ("<ButtonRelease-1>", "<space>"):
            self.bind(event, lambda _: self.flip())
        self._draw()

    def _draw(self):
        self.configure(image=self._faces[bool(self.variable.get())])

    def flip(self):
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()


class Field(tk.Frame):
    """A rounded text field with a hint. .entry is a normal Entry."""
    def __init__(self, parent, hint, size=12, color=PANEL, edge=LINE, radius=20):
        super().__init__(parent, bg=parent["bg"])
        self._edge, self._radius = edge, radius
        self._back = tk.Label(self, bg=parent["bg"], bd=0)
        self._back.place(x=0, y=0, relwidth=1, relheight=1)
        self.entry = tk.Entry(self, bg=color, fg=INK, insertbackground=INK, relief="flat", bd=0, font=(FONT, size))
        self.entry.pack(fill="x", padx=px(self, 14), pady=px(self, 9))
        self._hint = tk.Label(self, text=hint, bg=color, fg=MUTED, font=(FONT, size-1), bd=0, cursor="xterm")
        self._hint.bind("<Button-1>", lambda _: self.entry.focus_set())
        self._size = None
        self.bind("<Configure>", lambda e: self._draw(e.width, e.height, color))
        text = self._text = tk.StringVar(self)
        self.entry.configure(textvariable=text)
        text.trace_add("write", lambda *_: self._show_hint())
        self._show_hint()

    def hint(self, text):
        self._hint.configure(text=text)

    def _draw(self, w, h, color):
        if (w, h) != self._size and w > 4 and h > 4:
            self._size = w, h
            self._image = rounded(self, w, h, px(self, self._radius), color, self._edge)
            self._back.configure(image=self._image)

    def _show_hint(self):
        if self._text.get():
            self._hint.place_forget()
        else:
            self._hint.place(x=px(self, 16), rely=.5, anchor="w")


class Chat(tk.Frame):
    """The conversation as bubbles. A right click copies one."""
    KEEP = 150

    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self._canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(self, command=self._canvas.yview, style="P.Vertical.TScrollbar")
        bar.pack(side="right", fill="y")
        self._canvas.configure(yscrollcommand=bar.set)
        self._canvas.pack(side="left", fill="both", expand=True)
        self._inside = tk.Frame(self._canvas, bg=BG)
        self._id = self._canvas.create_window(0, 0, anchor="nw", window=self._inside)
        self._rows, self._width, self._later = [], 0, None
        self._canvas.bind("<Configure>", self._resize)
        self._inside.bind("<Configure>", lambda _: self._to_end())
        for widget in (self._canvas, self._inside):
            widget.bind("<MouseWheel>", self._wheel)

    def add(self, text, kind="pdive", color=INK):
        """kind: user, pdive or note (small, without a bubble)."""
        note = kind == "note"
        fill = {"user": STRONG, "pdive": PANEL, "note": BG}[kind]
        label = tk.Label(self._inside, text=text, bg=BG, fg="#ffffff" if kind == "user" else color, bd=0, justify="left",
                         font=(FONT, 9 if note else 11), compound="center")
        label.pack(anchor="e" if kind == "user" else "w", padx=px(self, 6), pady=(px(self, 1 if note else 5), px(self, 1 if note else 5)))
        label.bind("<MouseWheel>", self._wheel)
        label.bind("<Button-3>", lambda _: (self.clipboard_clear(), self.clipboard_append(text)))
        self._rows.append((label, fill, note, text))
        for old, *_ in self._rows[:-self.KEEP]:
            old.destroy()
        self._rows = self._rows[-self.KEEP:]
        self._shape(*self._rows[-1])

    def get(self, *_):
        return "\n\n".join(row[3] for row in self._rows)

    def _shape(self, label, fill, note, _):
        width = max(self._width, px(self, 320))
        label.configure(image="", wraplength=int(width*(.94 if note else .78)))
        if note:
            return
        w, h = label.winfo_reqwidth() + 2*px(self, 14), label.winfo_reqheight() + 2*px(self, 8)
        label._image = rounded(self, w, h, px(self, 17), fill, LINE if fill == PANEL else None)
        label.configure(image=label._image)

    def _resize(self, event):
        self._canvas.itemconfigure(self._id, width=event.width)
        if abs(event.width - self._width) > 8:
            self._width = event.width
            if self._later:
                self.after_cancel(self._later)
            self._later = self.after(60, self._again)
        self._to_end()

    def _again(self):
        self._later = None
        for row in self._rows:
            self._shape(*row)

    def _to_end(self):
        self._canvas.configure(scrollregion=(0, 0, 1, max(self._inside.winfo_reqheight(), self._canvas.winfo_height())))
        self._canvas.yview_moveto(1)

    def _wheel(self, event):
        self._canvas.yview_scroll(-event.delta//60, "units")


def dress(root):
    """Dropdowns and scroll bars in the same colours."""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("TCombobox", fieldbackground=SOFT, background=SOFT, foreground=INK, arrowcolor=INK, bordercolor=LINE,
                    lightcolor=SOFT, darkcolor=SOFT, padding=px(root, 6))
    style.map("TCombobox", fieldbackground=[("readonly", SOFT)], foreground=[("readonly", INK)], selectbackground=[("readonly", SOFT)],
              selectforeground=[("readonly", INK)])
    style.configure("P.Vertical.TScrollbar", background=LINE, troughcolor=BG, bordercolor=BG, lightcolor=LINE, darkcolor=LINE,
                    arrowcolor=BG, arrowsize=px(root, 8), gripcount=0)
    style.map("P.Vertical.TScrollbar", background=[("disabled", BG)], lightcolor=[("disabled", BG)], darkcolor=[("disabled", BG)],
              arrowcolor=[("disabled", BG)])
    for option, value in (("background", SOFT), ("foreground", INK), ("selectBackground", STRONG), ("selectForeground", PANEL),
                          ("font", (FONT, 10))):
        root.option_add(f"*TCombobox*Listbox.{option}", value)
