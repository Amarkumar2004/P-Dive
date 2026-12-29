"""The floating bar, P-Dive's main face, and the speech bubble of the pet: the same window with nothing but the words.

While P-Dive clicks, it lets clicks through so it is never in the way."""
import tkinter as tk

from desktop import ui
from desktop.ui import BG, FONT, INK, MUTED, PANEL, SOFT, STRONG, Backdrop, Chip, Field, Orb, px
from engines.overlay import style

# state -> (hint in the field, how the round button looks)
STATES = {"idle": ("Type here...", "off"), "live": ("Listening...", "listen"),
          "joining": ("Connecting...", "busy"), "thinking": ("Thinking...", "busy"),
          "working": ("Working. Esc twice to stop", "busy"), "asking": ("Yes or no?", "wait"),
          "downloading": ("Downloading...", "busy"), "paused": ("Paused while you use the PC", "wait"), "waiting": ("Limit reached, trying again soon", "wait"),
          "listening": ("Listening...", "listen")}
ACTIVE = {"downloading", "live", "joining", "thinking", "working", "asking", "paused", "waiting", "listening"}


class Pill:
    """on_send(text), on_mic(), on_stop(), on_answer(yes), on_full(), on_close()."""
    WIDTH, BUBBLE, REST = 480, 300, 9000    # pixels at 100% scale, as a bar and as the words of a pet, and ms until old words disappear

    def __init__(self, root, *, on_send, on_mic, on_stop, on_answer, on_full, on_close):
        self._send, self._answer = on_send, on_answer
        self.window = top = tk.Toplevel(root, bg=BG, padx=px(root, 9), pady=px(root, 8))
        top.withdraw()
        top.overrideredirect(True)
        top.attributes("-topmost", True, "-alpha", .99)
        self._width, self._at, self._state, self._fade = px(root, self.WIDTH), None, "idle", None

        self.bubble, self._over = False, None       # only the words, and the box of the pet that says them
        self.words = tk.Frame(top, bg=BG)
        look = {"bg": BG, "anchor": "w", "justify": "left", "wraplength": self._width - px(root, 50)}
        self.you = tk.Label(self.words, fg=MUTED, font=(FONT, 10), **look)
        self.text = tk.Label(self.words, fg=INK, font=(FONT, 11), **look)
        self.choice = tk.Frame(top, bg=BG)
        self.line = line = tk.Frame(top, bg=BG)
        line.pack(side="bottom", fill="x")
        self.orb = Orb(line, on_mic, 44)
        self.orb.pack(side="left")

        def button(parent, text, command, color=SOFT, side="left", **look):
            made = Chip(parent, text, command, color, **look)
            made.pack(side=side, padx=(px(root, 6), 0))
            return made
        self._button = button
        button(line, ui.CLOSE, on_close, BG, "right", icon=True, pad=9, size=8)
        button(line, ui.GROW, on_full, BG, "right", icon=True, pad=9, size=9)
        self._stop = button(line, ui.STOP, on_stop, STRONG, "right", icon=True, pad=10, size=9)
        self._stop.pack_forget()
        self.field = Field(line, STATES["idle"][0], 11, SOFT, None)
        self.field.pack(side="left", fill="x", expand=True, padx=(px(root, 6), 0))
        self.entry = self.field.entry
        self.entry.bind("<Return>", self._enter)
        self.entry.bind("<Escape>", lambda _: on_close())
        self._wide = tk.Frame(top, bg=BG, width=self._width)         # always equally wide
        self._wide.pack(side="bottom")
        self.back = Backdrop(top, 30)
        for part in (top, self.words, self.you, self.text, line):
            part.bind("<Button-1>", self._grab)
            part.bind("<B1-Motion>", self._move)
        top.bind("<FocusOut>", lambda _: self._rest())
        self.shown = False

    # Where it is. The lower edge stays, so the bar grows upwards.

    def _grab(self, event):
        self._from = event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y()

    def _move(self, event):
        x, y = event.x_root - self._from[0], event.y_root - self._from[1]
        self._at, self._over, self.back.tail = (x, y + self.window.winfo_height()), None, None
        self._place()

    def _place(self):
        if not self.shown:
            return
        top = self.window
        top.update_idletasks()
        w, h = top.winfo_reqwidth(), top.winfo_reqheight()
        if self._over:
            left, high, wide, _ = self._over
            self._at = left + wide//2 - w//2, high - px(top, 4)
        elif self._at is None:
            self._at = (top.winfo_screenwidth() - w)//2, top.winfo_screenheight() - px(top, 72)
        wide, high = top.winfo_vrootwidth() or top.winfo_screenwidth(), top.winfo_screenheight()
        x = min(max(self._at[0], top.winfo_vrootx()), top.winfo_vrootx() + wide - w)
        y = min(max(self._at[1] - h, 0), high - h)
        if self._over:
            self.back.tail = self._over[0] + self._over[2]//2 - x
        top.geometry(f"{w}x{h}+{x}+{y}")
        top.update_idletasks()
        self.back.place(x, y, w, h)

    def _enter(self, _):
        text = self.entry.get().strip()
        self.entry.delete(0, "end")
        if text:
            self._send(text)

    def show(self, focus=True, bubble=False, over=None):
        """over: the box (x, y, wide, high) of the pet that says it. bubble: only the words, and nothing if there are none."""
        if bubble and not (self.you["text"] or self.text["text"] or self.choice.winfo_children()):
            return
        if over or self._over:
            self._over, self._at, self.back.tail = over, None, None
        self.bubble = bubble
        self._compose()
        self.shown = True
        self._place()
        self.window.deiconify()
        self.window.lift()
        self.window.update_idletasks()
        style(self.window, through=self._state in {"working", "thinking"})
        self._place()
        self._rest()
        if focus:
            self.window.focus_force()
            self.entry.focus_set()

    def _compose(self):
        width = px(self.window, self.BUBBLE if self.bubble else self.WIDTH)
        self._wide.configure(width=width)
        for label in (self.you, self.text):
            label.configure(wraplength=width - px(self.window, 50))
        for part in (self.line, self.choice, self._wide):
            part.pack_forget()
        if not self.bubble:
            self.line.pack(side="bottom", fill="x")
        if self.choice.winfo_children():
            self.choice.pack(side="bottom", fill="x", padx=px(self.window, 8), pady=(0, px(self.window, 9)))
        self._wide.pack(side="bottom")

    def hide(self):
        self.shown = self.bubble = False
        self.window.withdraw()
        self.back.hide()

    def state(self, name):
        hint, orb = STATES.get(name, STATES["idle"])
        self._state = name
        self.field.hint(hint)
        self.orb.mode(orb)
        if name in ACTIVE:
            self._stop.pack(side="right", padx=(px(self.window, 6), 0), before=self.field)
        else:
            self._stop.pack_forget()
        if self.shown:
            style(self.window, through=name in {"working", "thinking"})
        self._rest()

    # What was heard, and what P-Dive says about it

    def _rest(self):
        """Words go away by themselves once nothing happens."""
        if self._fade:
            self.window.after_cancel(self._fade)
        self._fade = self.window.after(self.REST, self._clear) if self._state in {"idle", "live"} else None

    def _clear(self):
        self._fade = None
        self.you.configure(text="")
        self.text.configure(text="")
        if self._over and self.shown and (self.bubble or not self.entry.get() and self.window.focus_get() is not self.entry):
            self.hide()                     # the pet stays, and brings it back
        self._arrange()

    def _arrange(self):
        shown = False
        for label in (self.you, self.text):
            label.pack_forget()
            if label["text"]:
                label.pack(fill="x")
                shown = True
        self.words.pack_forget()
        if shown:
            self.words.pack(side="top", fill="x", padx=px(self.window, 14), pady=(px(self.window, 5), px(self.window, 8)))
        self._place()

    def heard(self, text):
        """The user's words, while they are still speaking too."""
        self.you.configure(text=text if len(text) < 200 else "\u2026" + text[-199:])
        self.text.configure(text="")
        self._arrange()
        self._rest()

    def say(self, text):
        self.text.configure(text=text if len(text) < 420 else text[:417] + "...")
        self._arrange()
        self._rest()

    def ask(self, question):
        for child in self.choice.winfo_children():
            child.destroy()
        self.choice.pack_forget()
        if question:
            text, sensitive = question
            self._button(self.choice, "Yes", lambda: self._answer(True), STRONG)
            self._button(self.choice, "No", lambda: self._answer(False), PANEL)
            self._compose()
            self.say(text)
        else:
            self._compose()
            self._place()
