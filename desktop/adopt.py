"""Choosing a pet, giving it a name and teaching it to hear that name. What is kept about it lies in storage."""
from dataclasses import asdict, dataclass
import json
import queue
import re
import tkinter as tk

from PIL import ImageTk

from desktop.pets import COATS, MOVES, PETS, WEARS, dressed, picture
from desktop.ui import BG, FONT, INK, LINE, MUTED, PANEL, SOFT, STRONG, Chip, Field, px, rounded

NAME, SAYINGS = "Cherry", 5
CALLS = r"(?:hey|hi|hai|hello|ok|okay|he|हे|हाय|ओके)"
AGAIN = {"length": "Only the name, please. Not too long and not too short.", "different": "That sounded different. Say it once more, the same way."}


@dataclass
class Home:
    """The pet of this PC."""
    kind: str = "puppy"
    name: str = NAME
    on: bool = True                     # does it sit on the taskbar
    wake: bool = True                   # does it listen for its name
    x: int | None = None
    coat: int = 0                       # which of its colours
    wear: str = "none"                  # what it has on


def load(path):
    """None if nobody has chosen a pet yet."""
    try:
        home = Home(**json.loads(path.read_text(encoding="utf-8")))
        good = home.kind in PETS and home.name == tidy(home.name) and (home.x is None or type(home.x) is int)
        good = good and type(home.coat) is int and 0 <= home.coat < len(COATS[home.kind]) and home.wear in WEARS
        return home if good else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def save(home, path):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(home), ensure_ascii=False), encoding="utf-8")
        return True
    except OSError:
        return False


def tidy(name):
    return " ".join(str(name).split())[:20].strip() or NAME


def without_name(text, name):
    """"Hey Cherry, open Notepad" -> "open Notepad". Empty if it was only called."""
    found = re.match(rf"\W*(?:{CALLS}\W+)?{re.escape(name)}(?!\w)[\s,.!?।-]*", text, re.I)
    return text[found.end():].strip() if found else text


class Adopt:
    """The page for it. lesson(hooks) opens the microphone and returns something with start() and close().

    done(home, sayings): home holds the choice, and sayings is None if the voice was left as it was. later(): closed without a choice."""
    def __init__(self, root, home, *, lesson, done, later, taught=False):
        self._lesson_of, self._done, self._later, self._taught, self._old = lesson, done, later, taught, home.name if home else ""
        self.kind, self._events, self._lesson, self._n, self._faces = home.kind if home else "puppy", queue.Queue(), None, 0, {}
        self._coats, self.wear = {home.kind: home.coat} if home else {}, home.wear if home else "none"
        self._cheer, self._mine, self._level = 0, None, 0.0
        self.window = page = tk.Toplevel(root, bg=BG, padx=px(root, 24), pady=px(root, 18))
        page.title("P-Dive: Your pet")
        page.resizable(False, False)
        page.protocol("WM_DELETE_WINDOW", self.close)
        page.bind("<Escape>", lambda _: self.close())
        self.title = tk.Label(page, bg=BG, fg=INK, font=(FONT, 16, "bold"))
        self.title.pack()
        self.note = tk.Label(page, bg=BG, fg=MUTED, font=(FONT, 10), wraplength=px(root, 400), justify="center", height=2)
        self.note.pack(pady=(px(root, 2), px(root, 10)))
        self._choose, self._teach = tk.Frame(page, bg=BG), tk.Frame(page, bg=BG)
        self._cards = {}
        grid = tk.Frame(self._choose, bg=BG)
        grid.pack()
        self._card = {on: rounded(page, px(root, 128), px(root, 128), px(root, 20), PANEL, STRONG if on else LINE) for on in (False, True)}
        for at, (kind, look) in enumerate(PETS.items()):
            card = tk.Canvas(grid, width=px(root, 128), height=px(root, 128), bg=BG, highlightthickness=0, cursor="hand2")
            back = card.create_image(0, 0, anchor="nw")
            face = card.create_image(px(root, 64), px(root, 54))
            card.create_text(px(root, 64), px(root, 114), text=look.title, fill=INK, font=(FONT, 9))
            card.grid(row=at//3, column=at % 3, padx=px(root, 5), pady=px(root, 5))
            card.bind("<Button-1>", lambda _, k=kind: self.pick(k))
            self._cards[kind] = card, back, face
        self._colors = tk.Canvas(self._choose, width=px(root, 220), height=px(root, 38), bg=BG, highlightthickness=0, cursor="hand2")
        self._colors.pack(pady=(px(root, 6), px(root, 4)))
        self._colors.bind("<Button-1>", lambda e: self.paint(e.x*len(COATS[self.kind])//px(root, 220)))
        line = tk.Frame(self._choose, bg=BG)
        line.pack()
        self._tile = {on: rounded(page, px(root, 54), px(root, 54), px(root, 13), PANEL, STRONG if on else LINE) for on in (False, True)}
        self._things = {}
        for wear in WEARS:
            tile = tk.Canvas(line, width=px(root, 54), height=px(root, 54), bg=BG, highlightthickness=0, cursor="hand2")
            self._things[wear] = tile, tile.create_image(0, 0, anchor="nw"), tile.create_image(px(root, 27), px(root, 28))
            tile.pack(side="left", padx=px(root, 2))
            tile.bind("<Button-1>", lambda _, w=wear: self.put_on(w))
        self.name = Field(self._choose, "Its name, such as Cherry", 12)
        self.name.pack(fill="x", padx=px(root, 5), pady=px(root, 12))
        self.name.entry.insert(0, home.name if home else NAME)
        self.name.entry.bind("<Return>", lambda _: self.teach())
        row = tk.Frame(self._choose, bg=BG)
        row.pack()
        for text, run, color in (("Next", self.teach, STRONG), ("Cancel" if home else "Not now", self.close, SOFT)):
            Chip(row, text, run, color).pack(side="left", padx=px(root, 4))

        self._big = tk.Label(self._teach, bg=BG)
        self._big.pack()
        self._dots = tk.Canvas(self._teach, width=px(root, 200), height=px(root, 34), bg=BG, highlightthickness=0)
        self._dots.pack(pady=(px(root, 8), px(root, 14)))
        row = tk.Frame(self._teach, bg=BG)
        row.pack()
        self.start_button = Chip(row, "Start listening", self.listen, STRONG)
        self.skip_button = Chip(row, "Without voice", lambda: self._finish(None), SOFT)
        for made in (self.start_button, self.skip_button, Chip(row, "Back", self.back, SOFT)):
            made.pack(side="left", padx=px(root, 4))
        self.back()
        page.update_idletasks()
        page.geometry(f"+{(page.winfo_screenwidth() - page.winfo_reqwidth())//2}"
                      f"+{max(0, (page.winfo_screenheight() - page.winfo_reqheight())//2 - px(root, 30))}")
        page.lift()
        self._tick()

    # The two steps

    def back(self):
        self._quiet()
        self._teach.pack_forget()
        self._choose.pack()
        self.title.configure(text="Choose your pet")
        self.note.configure(text="It sits above the taskbar, listens for its name and does the work.")
        self.pick(self.kind)
        self.name.entry.focus_set()

    def pick(self, kind):
        self.kind = kind
        for name, (card, back, _) in self._cards.items():
            card.itemconfigure(back, image=self._card[name == kind])
        self._dress()

    def paint(self, coat):
        self._coats[self.kind] = min(max(coat, 0), len(COATS[self.kind]) - 1)
        self._dress()

    def put_on(self, wear):
        self.wear = wear
        self._dress()

    def _dress(self):
        """Show the colours of the chosen pet, and the pet in each of the things it can wear."""
        mine, all_of, p = self._coats.get(self.kind, 0), COATS[self.kind], lambda n: px(self.window, n)
        self._colors.delete("all")
        for n in range(len(all_of)):
            look, x, y = dressed(self.kind, n), p(22) + n*p(44), p(19)
            if n == mine:
                self._colors.create_oval(x-p(16), y-p(16), x+p(16), y+p(16), outline=STRONG, width=2)
            self._colors.create_oval(x-p(12), y-p(12), x+p(12), y+p(12), fill=look.fur, outline=LINE)
            self._colors.create_arc(x-p(12), y-p(12), x+p(12), y+p(12), start=225, extent=180, fill=look.ear if look.ear != look.fur else look.light, outline=LINE)
        for wear, (tile, back, face) in self._things.items():
            tile.image = ImageTk.PhotoImage(picture(self.kind, "idle", 8, p(50), 0, mine, wear), master=self.window)
            tile.itemconfigure(back, image=self._tile[wear == self.wear])
            tile.itemconfigure(face, image=tile.image)

    def called(self):
        return tidy(self.name.entry.get())

    def teach(self):
        self._choose.pack_forget()
        self._teach.pack()
        self.title.configure(text=f"Say \"Hey {self.called()}\" {SAYINGS} times")
        self.note.configure(text="With a short pause each time. This stays on your PC and no recording is kept.")
        self.start_button.show("Start listening")
        self.skip_button.show("Keep the old voice" if self._taught and self.called() == self._old else "Without voice")
        self._mark(0)

    def listen(self):
        """The microphone opens only now, because the user pressed the button."""
        self._quiet()
        self._mark(0)
        mine, put = object(), self._events.put

        def hook(kind):
            return lambda value=None: put((mine, kind, value))
        self.note.configure(text=f"I am listening. Say \"Hey {self.called()}\".")
        self.start_button.show("Start again")
        try:
            made = self._lesson_of({kind: hook(kind) for kind in ("level", "said", "again", "learned", "ended")})
        except Exception:
            self._no_mic()
            return
        self._lesson, self._mine = made, mine
        made.start()

    def _no_mic(self):
        self._lesson = None
        self.note.configure(text="I cannot open a microphone. Check it in Windows, or go on without voice.")
        self.start_button.show("Try again")

    def _quiet(self):
        lesson, self._lesson, self._mine = self._lesson, None, None
        if lesson:
            lesson.close()

    def _mark(self, count):
        self._dots.delete("all")
        gap, r = px(self.window, 38), px(self.window, 11)
        for n in range(SAYINGS):
            x, y, full = px(self.window, 24) + n*gap, px(self.window, 17), n < count
            self._dots.create_oval(x-r, y-r, x+r, y+r, fill=STRONG if full else BG, outline=STRONG if full else LINE, width=2)
            self._dots.create_text(x, y, text="\u2713" if full else n+1, fill=PANEL if full else MUTED, font=(FONT, 9, "bold"))

    def _tick(self):
        while not self._events.empty():
            mine, kind, value = self._events.get_nowait()
            if self._lesson is None or mine is not self._mine:      # from a lesson that was closed
                continue
            if kind == "level":
                self._level = max(self._level, value)
            elif kind == "said":
                self._mark(value)
                self._cheer, left = 10, SAYINGS - value
                self.note.configure(text=f"Good! {left} more." if left else "I know my name now!")
            elif kind == "again":
                self.note.configure(text=AGAIN[value])
            elif kind == "learned":
                self._lesson = None
                self.window.after(900, lambda sayings=value: self._finish(sayings))
            elif kind == "ended":
                self._no_mic()
        self._animate()
        self._beat = self.window.after(90, self._tick)

    def _face(self, kind, state, side, level=0):
        n = self._n % MOVES[state][0]
        key = kind, state, n, side, level, self._coats.get(kind, 0), self.wear if kind == self.kind else "none"
        if key not in self._faces:
            if len(self._faces) > 160:
                self._faces.clear()
            self._faces[key] = ImageTk.PhotoImage(picture(*key), master=self.window)
        return self._faces[key]

    def _animate(self):
        self._n += 1
        self._level *= .7
        if self._choose.winfo_manager():
            for kind, (card, _, face) in self._cards.items():       # only the chosen one hops
                state = "happy" if kind == self.kind else "idle"
                card.image = self._face(kind, state, px(self.window, 92))
                card.itemconfigure(face, image=card.image)
        else:
            self._cheer = max(0, self._cheer - 1)
            state = "happy" if self._cheer else "listen" if self._lesson else "sleep"
            self._big.image = self._face(self.kind, state, px(self.window, 210), min(2, int(self._level*6)) if state == "listen" else 0)
            self._big.configure(image=self._big.image)

    # The end

    def _finish(self, sayings):
        if self.window.winfo_exists():
            home = Home(self.kind, self.called(), coat=self._coats.get(self.kind, 0), wear=self.wear)
            self._destroy()
            self._done(home, sayings)

    def close(self):
        self._destroy()
        self._later()

    def _destroy(self):
        self._quiet()
        self.window.after_cancel(self._beat)
        self.window.destroy()
