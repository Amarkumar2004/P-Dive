"""Click-through marks on the screen: a frame around one item, and a thin ring while P-Dive works. Tk thread only."""
import ctypes
import tkinter as tk

EDGE, KEY, COLOR = 5, "#010203", "#141414"
BLACK, GREY = "#141414", "#8a8a90"
CLICK_THROUGH = 0x20


def style(window, through=True):
    """Never activated and absent from the taskbar. through lets every click reach what lies below."""
    user = ctypes.windll.user32
    user.GetAncestor.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(user.GetAncestor(ctypes.c_void_p(window.winfo_id()), 2) or window.winfo_id())
    now = user.GetWindowLongW(handle, -20) | 0x80000 | 0x80
    user.SetWindowLongW(handle, -20, now | CLICK_THROUGH | 0x08000000 if through else now & ~(CLICK_THROUGH | 0x08000000))


class Overlay:
    def __init__(self, root):
        self.root = root
        self.window = self._ring = self._arrow = None
        self._at, self._glide = None, 0

    def _frame(self, box, edge, color, label=""):
        x, y, w, h = box[0]-edge, box[1]-edge, box[2]+2*edge, box[3]+2*edge
        top = tk.Toplevel(self.root, bg=KEY)
        top.withdraw()
        top.overrideredirect(True)
        top.attributes("-topmost", True, "-transparentcolor", KEY)
        # Black with a white line, so it shows on light and dark pages.
        outer = tk.Frame(top, bg=KEY, highlightthickness=max(2, edge-2), highlightbackground=color, width=w, height=h)
        outer.pack_propagate(False)
        outer.pack()
        tk.Frame(outer, bg=KEY, highlightthickness=2, highlightbackground="white").pack(fill="both", expand=True)
        if label:
            tk.Label(top, text=label, bg=color, fg="white", font=("Segoe UI", 11, "bold"), padx=8, pady=3,
                     wraplength=380, justify="left").pack(anchor="w")
        top.geometry(f"+{x}+{y}")
        top.update_idletasks()
        style(top)
        top.deiconify()
        return top

    def show(self, box, label=""):
        self.hide()
        self.window = top = self._frame(box, EDGE, COLOR, label)
        top.after(12000 if label else 6000, lambda: self.hide() if self.window is top else None)

    def hide(self):
        if self.window:
            self.window.destroy()
            self.window = None

    def cursor(self, x, y):
        """P-Dive's own pointer. It glides to where the next step happens, also when the real mouse stays put."""
        if self._arrow is None:
            self._arrow = top = tk.Toplevel(self.root, bg=KEY)
            top.withdraw()
            top.overrideredirect(True)
            top.attributes("-topmost", True, "-transparentcolor", KEY)
            art = tk.Canvas(top, width=92, height=40, bg=KEY, highlightthickness=0)
            art.create_polygon(3, 3, 3, 25, 9, 20, 14, 30, 18, 28, 13, 18, 21, 18, fill=BLACK, outline="white", width=2)
            art.create_rectangle(24, 20, 74, 37, fill=BLACK, outline="")
            art.create_text(49, 28, text="P-Dive", fill="white", font=("Segoe UI", 8, "bold"))
            art.pack()
            top.update_idletasks()
            style(top)
        self._glide += 1
        turn, start = self._glide, self._at or (x+120, y+80)
        self._at = x, y

        def step(n):
            if turn != self._glide or self._arrow is None:
                return
            part = 1 - (1 - n/8)**2
            self._arrow.geometry(f"+{round(start[0]+(x-start[0])*part)+2}+{round(start[1]+(y-start[1])*part)+2}")
            if n == 1:
                self._arrow.deiconify()
                self._arrow.lift()
            self._arrow.after(16, lambda: step(n+1)) if n < 8 else self._arrow.after(2500, lambda: rest())

        def rest():
            if turn == self._glide and self._arrow is not None:
                self._arrow.withdraw()
                self._at = None
        step(1)

    def ring(self, color=None):
        """Black while P-Dive acts, grey while it waits for the user, None for off."""
        if self._ring:
            self._ring.destroy()
            self._ring = None
        if color:
            self._ring = self._frame((4, 4, self.root.winfo_screenwidth()-8, self.root.winfo_screenheight()-8), 4, color)
