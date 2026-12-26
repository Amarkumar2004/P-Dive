"""P-Dive's windows. No network client is loaded until the user has agreed to use the AI."""
import ctypes
import hashlib
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import winsound

from core import __version__, keystore, messages
from core.contracts import RequestError
from core.services import GEMINI, SERVICES, detect, service
from desktop.controller import Controller
from desktop.pill import ACTIVE, STATES as PILL_STATES, Pill
from desktop import ui
from desktop.ui import BG, FONT, INK, MUTED, PANEL, SOFT, STRONG, WARN, Chat, Chip, Field, Orb, Switch, px
from engines.apps import pc
from engines.files import prepare
from engines import native
from engines.memory import Later, SavedTasks
from engines.input import Desktop
from engines.interruption import HOTKEY, OPEN_KEY, EscTwice, Hotkey, StopSignal
from engines.overlay import BLACK, GREY, Overlay
from engines.planner import language
from engines.voice import Voice, languages

AUTO = "Window: Auto detect"
WISHES = keystore.PATH.with_name("wishes.txt")       # storage is never committed
LATER = keystore.PATH.with_name("later.json")         # work and reminders for a set time
TASKS = keystore.PATH.with_name("tasks.json")         # work the user gave a name
SPEAKS = keystore.PATH.with_name("language.txt")      # what the user chose to speak
AGREED = keystore.PATH.with_name("agreed.txt")       # the text the user said yes to, as a hash. Gone when the AI is switched off
EXAMPLES = "Play a song on YouTube", "What is on my screen?", "Open Notepad"
DEFAULT_MIC, DETECT = "Microphone: Auto detect", "Service: Auto detect"
STATES = {"idle": "Ready", "live": "LIVE", "joining": "Connecting...", "thinking": "Thinking...", "working": "Working...", "asking": "Waiting for your answer",
          "waiting": "Limit reached, trying again soon", "listening": "Listening...", "downloading": "Downloading...", "paused": "Paused while you use the PC"}


def connect():
    """Load the key and the network client. Called only after the user turns the AI on."""
    import providers
    from engines.apps import installed
    brain = providers.connect(keystore.load())
    threading.Thread(target=installed.installed, name="pdive-apps", daemon=True).start()    # so the first "open" is quick
    return brain


def who():
    """The service of the saved key: who would get the data."""
    try:
        saved = keystore.load()
        return service(saved.service, saved.address)
    except RequestError:
        return GEMINI


def check_key(saved):
    """Ask the key's own service whether it is good. Returns the models it may use, the fitting one first."""
    import providers
    return providers.connect(saved).models()


class App:
    def __init__(self, root, *, desktop=None, voice=None, hotkey=Hotkey, log=lambda code, ms, spent=None: None, connect=connect,
                 consent=lambda text: messagebox.askokcancel("P-Dive", text),
                 save_key=keystore.save, check_key=check_key, remove_key=keystore.remove, who=who, wishes=WISHES, agreed=None, speaks=None, **controller):
        self._connect, self._consent, self._save_key, self.key_page = connect, consent, save_key, None
        self._remove_key = remove_key
        self._check_key, self._who, self.service, self._speaks = check_key, who, who(), speaks
        self._wishes, self._shrunk, self._agreed, self._refused, self._state = wishes, False, agreed, False, "idle"
        self.root, self.events, self.windows = root, queue.Queue(), []
        root.title("P-Dive")
        root.geometry(f"{px(root, 500)}x{px(root, 690)}")
        root.minsize(px(root, 460), px(root, 640))
        root.configure(bg=BG)
        ui.app_icon(root)
        # The window list has its own helper, so a long step never freezes the STOP button.
        self._servers = [] if desktop else [native.Server() for _ in range(3)]
        self._lister = desktop or Desktop(run=self._servers[1])
        self.controller = Controller(desktop or Desktop(run=self._servers[0]), StopSignal(), voice or Voice(), lambda: self.hotkey.armed,
                                     lambda kind, value: self.events.put((kind, value)), log=log, **controller)
        self.controller.screen = self._watch_screen
        self.controller.keep_wishes = self._keep_wishes
        self.controller.wishes = wishes.read_text(encoding="utf-8")[:1000] if wishes.exists() else ""
        self.hotkey = hotkey(self.controller.halt, lambda: self.events.put(("open", None)))
        self._esc = EscTwice(self.controller.halt_goal_only, lambda: self.controller.piloting,
                             lambda: time.monotonic() < self.controller.pilot.own_esc)
        self.overlay = Overlay(root)
        self.allow, self.speak = tk.BooleanVar(value=False), tk.BooleanVar(value=False)
        self.gemini, self.mode = tk.BooleanVar(value=False), tk.StringVar(value="AI OFF")
        self.pictures, self.risky_only, self.talk, self.slow = (tk.BooleanVar(value=False) for _ in range(4))
        self._ticked, self.at_start = 0.0, tk.BooleanVar(value=pc.starts_with_windows())
        self._voice_ok = self._ready_told = self._live_ok = False
        self.status, self.place = tk.StringVar(value=STATES["idle"]), tk.StringVar()
        self.receiver = tk.StringVar()
        self._build()
        self._served()
        self._speak(self._spoken())
        ui.title_bar(root)
        self.pill = Pill(root, on_send=self.send, on_mic=self.mic, on_stop=self.stop_work, on_answer=self.answer,
                         on_full=self.full, on_close=self.leave)
        root.bind("<Escape>", lambda _: self.halt())
        root.protocol("WM_DELETE_WINDOW", self.close)
        if not self.hotkey.armed:
            self.write(messages.result("no_stop", "en"), WARN)
        self._poll()

    def _build(self):
        root = self.root
        ui.dress(root)
        gap = px(root, 18)

        def row(parent=root, **pack):
            frame = tk.Frame(parent, bg=parent["bg"])
            frame.pack(fill="x", padx=gap if parent is root else 0, **pack)
            return frame

        def button(parent, text, command, color=SOFT, side="left", **look):
            made = Chip(parent, text, command, color, **look)
            made.pack(side=side, padx=(0, px(root, 8)) if side == "left" else (px(root, 8), 0))
            return made
        self._button = button

        top = row(pady=(px(root, 14), px(root, 8)))
        name = tk.Frame(top, bg=BG)
        name.pack(side="left")
        tk.Label(name, text="P-Dive", bg=BG, fg=INK, font=(FONT, 15, "bold"), anchor="w").pack(fill="x")
        tk.Label(name, textvariable=self.status, bg=BG, fg=MUTED, anchor="w", font=(FONT, 9)).pack(fill="x")
        self.gear = button(top, ui.GEAR, self.open_settings, BG, "right", icon=True, size=11, pad=10)
        button(top, ui.SMALL, self.small, BG, "right", icon=True, size=11, pad=10)

        tk.Label(root, textvariable=self.place, bg=BG, fg=MUTED, font=(FONT, 8)).pack(side="bottom", pady=(0, px(root, 8)))
        entry = row(side="bottom", pady=(px(root, 6), px(root, 6)))
        self.orb = Orb(entry, self.mic, 52)
        self.orb.pack(side="right", padx=(px(root, 4), 0))
        self._stop = button(entry, ui.STOP, self.stop_work, STRONG, side="right", icon=True, size=10, pad=11)
        self._stop.pack_forget()
        field = self._field = Field(entry, "Type here...")
        field.pack(side="left", fill="x", expand=True)
        self.entry = field.entry
        self.entry.bind("<Return>", lambda _: self.send())
        self.choices = row(side="bottom", pady=px(root, 4))
        self._body = row(expand=True)
        self._body.pack_configure(fill="both")
        self.log = Chat(self._body)
        self._settings = tk.Frame(self._body, bg=BG)
        self._build_settings(row, button)

        self._hello = tk.Frame(self._body, bg=BG)
        middle = tk.Frame(self._hello, bg=BG)
        middle.place(relx=.5, rely=.46, anchor="center")
        big = Orb(middle, self.mic, 116)
        big.pack(pady=(0, px(root, 14)))
        tk.Label(middle, text="What should I do?", bg=BG, fg=INK, font=(FONT, 16, "bold")).pack()
        tk.Label(middle, text="In any language", bg=BG, fg=MUTED, font=(FONT, 10)).pack(pady=(px(root, 2), px(root, 18)))
        for example in EXAMPLES:
            Chip(middle, example, lambda text=example: self.send(text), PANEL).pack(pady=px(root, 3))
        tk.Label(middle, text=f"{OPEN_KEY}: open and talk\nEsc twice: stop the task      {HOTKEY}: stop everything      v{__version__}", bg=BG, fg=MUTED,
                 font=(FONT, 8)).pack(pady=(px(root, 18), 0))
        self._page = self._hello
        self._hello.pack(fill="both", expand=True)
        self.entry.focus_set()

    def _build_settings(self, row, button):
        root = self.root

        def card(title):
            tk.Label(self._settings, text=title, bg=BG, fg=MUTED, anchor="w", font=(FONT, 9, "bold")).pack(fill="x", pady=(px(root, 5), px(root, 3)))
            box = tk.Frame(self._settings, bg=PANEL, padx=px(root, 12), pady=px(root, 5))
            box.pack(fill="x")
            return box

        def check(box, text, variable, command, hint=""):
            line = row(box, pady=px(root, 1))
            Switch(line, variable, command).pack(side="right")
            tk.Label(line, text=text, bg=PANEL, fg=INK, anchor="w", font=(FONT, 10)).pack(side="left")
            tk.Label(line, text=hint, bg=PANEL, fg=MUTED, anchor="w", font=(FONT, 8)).pack(side="left", padx=px(root, 8))
            return line

        work = card("CONTROL")
        check(work, "Allow PC control", self.allow, self.toggle)
        check(work, "Confirm only risky actions", self.risky_only, self.toggle)
        check(work, "Slow mode", self.slow, self.toggle)
        check(work, "Start with Windows", self.at_start, self.toggle_start, "microphone stays off")
        self.combo = ttk.Combobox(work, state="readonly", values=[AUTO], font=(FONT, 10), postcommand=self.find)
        self.combo.current(0)
        self.combo.pack(fill="x", pady=px(root, 4))
        self.combo.bind("<<ComboboxSelected>>", self.select)
        mind = card("AI MODEL")
        line = check(mind, "Enable AI", self.gemini, self.toggle_gemini)
        tk.Label(line, textvariable=self.receiver, bg=PANEL, fg=MUTED, anchor="w", font=(FONT, 8)).pack(side="left")
        check(mind, "Share window screenshots", self.pictures, self.toggle_pictures)
        line = row(mind, pady=px(root, 4))
        self.key_button = button(line, "Paste API key", self.ask_key, STRONG)
        tk.Label(line, text="Gemini, OpenAI, Claude, Groq or any other", bg=PANEL, fg=MUTED, font=(FONT, 8)).pack(side="left", padx=px(root, 4))
        line = row(mind, pady=px(root, 2))
        button(line, "Instructions", self.ask_wishes)
        button(line, "Clear history", self.forget)
        button(line, "Saved tasks", self.show_tasks)
        voice = card("VOICE")
        check(voice, "Read answers aloud", self.speak, self.toggle)
        self.speech = ttk.Combobox(voice, state="readonly", values=[languages.AUTO, *languages.SPOKEN], font=(FONT, 10))
        self.speech.current(0)
        self.speech.pack(fill="x", pady=px(root, 4))
        self.speech.bind("<<ComboboxSelected>>", self.select_speech)
        line = row(voice, pady=px(root, 4))
        button(line, "Test microphone", self.controller.find_mic, side="right")
        self.mics = ttk.Combobox(line, state="readonly", values=[DEFAULT_MIC], font=(FONT, 10), postcommand=self.find_mics)
        self.mics.current(0)
        self.mics.pack(side="left", fill="x", expand=True)
        self.mics.bind("<<ComboboxSelected>>", self.select_mic)

    def open_settings(self):
        """The settings take the place of the conversation, and the same button brings it back."""
        opened = bool(self._settings.winfo_manager())
        (self._settings if opened else self._page).pack_forget()
        (self._page if opened else self._settings).pack(fill="both", expand=True)
        self.gear.show(ui.GEAR if opened else ui.BACK)

    # Actions

    def write(self, text, color=INK):
        if self._page is self._hello:       # the first message ends the welcome
            self._page = self.log
            if self._hello.winfo_manager():
                self._hello.pack_forget()
                self.log.pack(fill="both", expand=True)
        mine = text.startswith(("> ", "You: ")) and color == STRONG
        self.log.add(text.removeprefix("> ").removeprefix("You: ") if mine else text,
                     "user" if mine else "note" if color == MUTED else "pdive", color)

    def send(self, text=None, **how):
        text = (text or self.entry.get()).strip()
        if text:
            self.entry.delete(0, "end")
            if not self.controller.asking:      # its buttons stay until the question is over
                self.clear()
            self.write("> " + text, STRONG)
            self.pill.heard(text)
            self.wake()
            self.controller.submit(text, **how)

    # One way in: whoever speaks or types reaches the same mind

    def _terms(self):
        return messages.live(self.service.company, self.service.live, self.service.ears)

    def _served(self):
        """The service of the saved key may have changed."""
        self.service = self._who()
        self.receiver.set(f"Current: {self.service.name}"[:60])

    # Which language the user speaks

    def _spoken(self):
        try:
            return self._speaks.read_text(encoding="utf-8").strip() if self._speaks else ""
        except (OSError, ValueError):
            return ""

    def _speak(self, choice):
        """It helps the ears, and makes the short words of that language count as yes, no and stop."""
        choice = choice if choice in languages.SPOKEN else ""
        self.speech.set(choice or languages.AUTO)
        self.controller.hints = hints = languages.codes(choice)
        language.speaks(languages.short(hints))
        if self.controller.brain is not None:
            self.controller.brain.spoken = languages.names(choice, hints)

    def select_speech(self, _=None):
        self._speak(self.speech.get())
        if self._speaks:
            try:
                self._speaks.write_text(self.speech.get(), encoding="utf-8")
            except OSError:
                self.write("This setting could not be saved.", WARN)
        if self.controller.live:            # the open session was started for the other language
            self.toggle_talk()

    def _stamp(self):
        return hashlib.sha256(self._terms().encode()).hexdigest()

    def agreed(self):
        """Did the user say yes to this very text before?"""
        try:
            return self._agreed is not None and self._agreed.read_text(encoding="ascii").strip() == self._stamp()
        except (OSError, ValueError):
            return False

    def wake(self):
        """Typed words go to the AI too, not to the few fixed phrases. The first time the user is asked."""
        if self.controller.brain is not None or self._agreed is None or self._refused:
            return
        if not self._allow_live():
            self._refused = True            # asked once, then the fixed phrases until the microphone is pressed
            return
        self.gemini.set(True)
        self.toggle_gemini(consented=True)
        self._free()

    def _free(self):
        """Work alone, and ask only before risky steps. The user agreed to this together with LIVE."""
        if self.controller.brain is None:
            return
        self.pictures.set(True)
        self.allow.set(True)
        self.risky_only.set(True)
        self.controller.pictures = True
        self.toggle()

    def mic(self):
        """The round button: listen, or stop listening."""
        self._refused = False
        self.flip_talk()

    def stop_work(self):
        """Stop the task and keep listening. With no task it closes the microphone."""
        if self.controller.piloting:
            self.controller.halt_goal_only()
            self.clear()
        else:
            self.halt()

    def leave(self):
        """Close the bar. What cannot be seen must not listen."""
        self.pill.hide()
        if self.controller.live:
            self.flip_talk()

    def halt(self):
        self.controller.halt()
        self.clear()
        self.status.set("Stopped")

    def toggle(self):
        self.controller.allow_actions = self.allow.get()
        self.controller.speak_replies = self.speak.get()
        self.controller.each_step = not self.risky_only.get()
        self.controller.slow = self.slow.get()

    def toggle_start(self):
        if not pc.start_with_windows(self.at_start.get()):
            self.at_start.set(pc.starts_with_windows())
            self.write("Windows did not save this setting.", WARN)

    def _need_gemini(self, box, text):
        """A switch that sends more: the AI must be on, and the user agrees to this part by itself."""
        if self.controller.brain is None:
            self.write("Turn the AI on first.", WARN)
            box.set(False)
        elif box.get() and not self._consent(text):
            box.set(False)
        return box.get()

    def toggle_pictures(self):
        self.controller.pictures = self._need_gemini(self.pictures, messages.pictures(self.service.company))

    def _allow_voice(self):
        if not self._voice_ok:
            self._voice_ok = self.controller.cloud_voice = self._consent(messages.voice(self.service.company))
        return self._voice_ok

    def flip_talk(self):
        self.talk.set(not self.talk.get())
        self.toggle_talk()

    def _allow_live(self):
        """Asked once. The answer is kept until the AI is switched off or the text changes, which names the service."""
        self._live_ok = self._live_ok or self.agreed()
        if not self._live_ok:
            self._live_ok = bool(self._consent(self._terms()))
            if self._live_ok and self._agreed is not None:
                try:
                    self._agreed.write_text(self._stamp(), encoding="ascii")
                except OSError:
                    pass                    # then it asks again next time
        return self._live_ok

    def toggle_talk(self):
        """LIVE: one open session that sees the screen, hears the user and works. It brings its own consent."""
        on = self.talk.get()
        self.talk.set(False)
        self._ready_told = False
        self.controller.talk(False)
        if not on:
            self._on_state("idle")
            return
        if self.controller.brain is None:
            self.gemini.set(True)
            self.toggle_gemini(consented=self._allow_live())
        elif not self._allow_live():
            return
        if self.controller.brain is None:
            return
        self._free()
        if not self.service.ears:           # typing works, and that is on now
            self.write(self._pick(messages.GEMINI["no_ears"]), WARN)
            return
        self.talk.set(True)
        self.controller.talk(True)
        self._on_state("joining")

    def _pick(self, texts):
        return messages.pick(texts, self.controller.language)

    def _watch_screen(self, put, stop, busy):
        """Called by the live session once it is open."""
        from engines.screen.stream import ScreenStream
        if self._servers:
            ScreenStream(put, Desktop(run=self._servers[2]).rows, stop, busy).start()

    def _on_live_ready(self, _):
        if self.talk.get() and not self._ready_told:
            self.write("LIVE. Speak or type, in any language.", MUTED)
            if self._agreed is not None and self.root.state() == "normal":
                self.small()                # the bar is enough, and leaves the screen free
        self._ready_told = True
        self._idle()

    def _idle(self):
        """The resting state: listening when LIVE is on."""
        name = "live" if self.controller.live else "idle"
        self._show(name if name == "idle" or self._ready_told else "joining")

    def _show(self, name):
        self._state = name
        self.status.set(STATES[name])
        self.pill.state(name)
        self.orb.mode(PILL_STATES[name][1])
        if name in ACTIVE:
            self._stop.pack(side="right", padx=(px(self.root, 8), 0), before=self._field)
        else:
            self._stop.pack_forget()

    def listen(self):
        """The AI understands any language. Without consent the small offline recognizer is used."""
        if self.controller.live:
            self.write("LIVE is on, just speak.", MUTED)
            return
        if self.controller.brain is not None and self.service.ears:
            self._allow_voice()
        self.controller.listen()

    def find_mics(self):
        self.mics["values"] = [DEFAULT_MIC, *self.controller.voice.mics()]

    def select_mic(self, _=None):
        self.controller.voice.mic = "" if self.mics.current() == 0 else self.mics.get()

    def small(self):
        self.root.iconify()
        self.pill.show()

    def full(self):
        """The big window, with the conversation and the settings."""
        self.pill.hide()
        self.root.deiconify()
        self.root.lift()

    def forget(self):
        self.controller.pilot.forget()
        self.write("The tasks of this session are forgotten.", MUTED)

    def _keep_wishes(self, text):
        try:
            self._wishes.write_text(text, encoding="utf-8")
            return True
        except OSError:
            return False

    def ask_wishes(self):
        """Standing wishes, such as a favourite browser. Kept on this PC and sent only while the AI is on."""
        page = tk.Toplevel(self.root, bg=BG, padx=18, pady=14)
        page.title("P-Dive: Instructions")
        page.geometry(f"+{self.root.winfo_rootx() + 30}+{self.root.winfo_rooty() + 150}")
        tk.Label(page, bg=BG, fg=INK, justify="left", wraplength=440, font=(FONT, 10),
                 text="What should I always keep in mind? For example: answer in Hindi, open websites in Chrome.\n"
                      f"Do not write passwords here. With the AI on, this is sent to {self.service.company}.").pack(fill="x", pady=(0, 8))
        box = tk.Text(page, width=50, height=6, bg=PANEL, fg=INK, insertbackground=INK, relief="flat", font=(FONT, 11))
        box.insert("1.0", self.controller.wishes)
        box.pack(pady=(0, 8))

        def save():
            text = box.get("1.0", "end").strip()[:1000]
            if not self._keep_wishes(text):
                self.write("The instructions could not be saved.", WARN)
                return
            self.controller.wishes = text
            page.destroy()
        self._button(page, "Save", save, STRONG)
        self._button(page, "Cancel", page.destroy)
        box.focus_set()

    def show_tasks(self):
        """The work the user gave a name. Saved by saying so, and thrown away here."""
        page, tasks = tk.Toplevel(self.root, bg=BG, padx=18, pady=14), self.controller.pilot.tasks
        page.title("P-Dive: Saved tasks")
        page.geometry(f"+{self.root.winfo_rootx() + 30}+{self.root.winfo_rooty() + 150}")
        tk.Label(page, bg=BG, fg=INK, justify="left", wraplength=440, font=(FONT, 10),
                 text="To make one, say or type: \"remember as study mode: close YouTube, open Notepad, set the volume to 20\". "
                      f"Then just say \"study mode\".\nWith the AI on, these are sent to {self.service.company} with every task.").pack(fill="x", pady=(0, 8))
        rows = tk.Frame(page, bg=BG)
        rows.pack(fill="x")
        later = self.controller.pilot.later

        def fill():
            for child in rows.winfo_children():
                child.destroy()
            for name, work in tasks.all.items():
                line = tk.Frame(rows, bg=PANEL, padx=10, pady=6)
                line.pack(fill="x", pady=2)
                self._button(line, "Hatao", lambda n=name: (tasks.forget(n), fill()), side="right")
                tk.Label(line, text=f"{name}\n{work if len(work) < 120 else work[:119] + chr(8230)}", bg=PANEL, fg=INK, anchor="w", justify="left",
                         wraplength=330, font=(FONT, 9)).pack(side="left", fill="x")
            for row in later.all:
                line = tk.Frame(rows, bg=PANEL, padx=10, pady=6)
                line.pack(fill="x", pady=2)
                self._button(line, "Hatao", lambda r=row: (later.forget(r["text"]), fill()), side="right")
                tk.Label(line, text=f"{'Daily ' if row['daily'] else ''}{later.when(row['at'])}{' (reminder)' if row['remind'] else ''}\n{row['text'][:120]}",
                         bg=PANEL, fg=INK, anchor="w", justify="left", wraplength=330, font=(FONT, 9)).pack(side="left", fill="x")
            if not tasks.all and not later.all:
                tk.Label(rows, text="No saved tasks yet.", bg=BG, fg=MUTED, anchor="w", font=(FONT, 9)).pack(fill="x")
        fill()
        self._button(page, "OK", page.destroy, STRONG)

    def toggle_gemini(self, consented=None):
        self.controller.halt()
        self.controller.talk(False)
        self.controller.brain, self.controller.pictures = None, False
        self.controller.pilot.forget()
        self.pictures.set(False)
        self.talk.set(False)
        self.mode.set("AI OFF")
        if not self.gemini.get():
            self._live_ok = False
            if self._agreed is not None:
                self._agreed.unlink(missing_ok=True)
            return
        self.gemini.set(False)
        if not (self._consent(messages.consent(self.service.company)) if consented is None else consented):
            return
        try:
            self.controller.brain = self._connect()
        except RequestError as exc:
            self.write(self._pick(messages.GEMINI.get(exc.code, messages.GEMINI["provider"])), WARN)
            if exc.code == "missing_key":
                self.ask_key()
        except Exception:
            self.write(self._pick(messages.GEMINI["provider"]), WARN)
        else:
            self.gemini.set(True)
            self.mode.set("AI ON")
            self._speak(self.speech.get())

    def ask_key(self):
        """A small page for the key of any service. It does not block the main window, so STOP keeps working."""
        if self.key_page and self.key_page.winfo_exists():
            self.key_page.lift()
            return
        page = self.key_page = tk.Toplevel(self.root, bg=BG, padx=18, pady=14)
        page.title("P-Dive: API key")
        page.resizable(False, False)
        page.geometry(f"+{self.root.winfo_rootx() + 30}+{self.root.winfo_rooty() + 150}")
        private = "Encrypted on this PC for your Windows account. It is sent only to the service it belongs to."
        note, by_name, busy = tk.StringVar(value=private), {s.name: s for s in SERVICES.values()}, []

        def label(**options):
            made = tk.Label(page, bg=BG, anchor="w", justify="left", wraplength=440, **options)
            made.pack(fill="x", pady=(0, 8))
            return made

        def box(**options):
            return tk.Entry(page, width=46, bg=PANEL, fg=INK, insertbackground=INK, relief="flat", font=(FONT, 12), **options)
        label(text="Paste any API key", fg=INK, font=(FONT, 13, "bold"))
        entry = box(show="\u2022")
        entry.pack(fill="x", ipady=7, pady=(0, 8))
        chosen = ttk.Combobox(page, state="readonly", values=[DETECT, *by_name], font=(FONT, 10))
        chosen.current(0)
        chosen.pack(fill="x", pady=(0, 8))
        where, model = tk.Frame(page, bg=BG), ttk.Combobox(page, font=(FONT, 10))
        tk.Label(where, text="Address, such as https://host/v1 or http://localhost:11434/v1", bg=BG, fg=MUTED, anchor="w", font=(FONT, 9)).pack(fill="x")
        address = tk.Entry(where, bg=PANEL, fg=INK, insertbackground=INK, relief="flat", font=(FONT, 11))
        address.pack(fill="x", ipady=5, pady=(0, 8))
        said = label(textvariable=note, fg=MUTED, font=(FONT, 9))

        def about():
            return by_name.get(chosen.get()) or detect(entry.get())

        def look(_=None):
            """Show whose key it is, and the address field only where it is needed."""
            model.pack_forget()
            model.set("")
            found = about()
            if found and found.id == "custom":
                where.pack(fill="x", before=said)
            else:
                where.pack_forget()
            if entry.get().strip():
                note.set(f"{found.name}. {private}" if found else "I cannot tell whose key this is. Choose the service above.")
        chosen.bind("<<ComboboxSelected>>", look)
        entry.bind("<KeyRelease>", look)
        entry.bind("<<Paste>>", lambda _: page.after(20, look), add="+")

        def save(_=None):
            found = about()
            if busy:
                return
            if found is None:
                note.set("I cannot tell whose key this is. Choose the service above.")
                return
            form = detect(entry.get())
            if form and found.id not in {form.id, "custom"}:        # it would be shown to the wrong company
                note.set(f"This looks like a key of {form.name}, not of {found.name}. Choose {form.name} or paste the other key.")
                return
            saved = keystore.Saved(entry.get().strip(), found.id, model.get().strip(), address.get().strip() if found.id == "custom" else "")
            try:
                service(saved.service, saved.address)
            except RequestError:
                note.set("This address does not work. It must start with https://, or http:// for a program on this PC.")
                return
            if found.id != "custom" and len(saved.key) < 16:
                note.set("This does not look like a whole key. Copy and paste it again.")
                entry.delete(0, "end")
                return
            note.set(f"Asking {found.name if found.id != 'custom' else 'the service'}...")
            busy.append(True)
            answers = queue.Queue()

            def ask():
                try:
                    answers.put(("", self._check_key(saved)))
                except RequestError as exc:
                    answers.put((exc.code, []))
                except Exception:
                    answers.put(("provider", []))
            threading.Thread(target=ask, name="pdive-key", daemon=True).start()

            def wait():
                if not page.winfo_exists():     # closed meanwhile: nothing is saved
                    return
                try:
                    code, models = answers.get_nowait()
                except queue.Empty:
                    page.after(40, wait)
                    return
                busy.clear()
                keep(saved, found, code, models)
            wait()

        def keep(saved, found, code, models):
            if code in {"auth", "missing_key"}:
                note.set(f"{found.name} did not accept this key. Check that it is complete and still valid.")
                return
            if code in {"network", "timeout"}:
                note.set("I cannot reach the service. Check the internet" + (" and the address." if found.id == "custom" else "."))
                return
            if not saved.model and not found.models and found.id != "gemini":
                model["values"] = models
                model.pack(fill="x", pady=(0, 8), before=said)
                note.set("The key works. Choose a model that can see pictures if there is one, then press Save again." if models
                         else "Write the name of the model above, then press Save again.")
                return
            best = saved.model or (models[0] if models and found.id != "gemini" else "")
            try:
                self._save_key(saved.key, service=saved.service, model=best, address=saved.address)
            except ValueError:
                note.set("This does not look like a key. Copy and paste it again.")
                return
            except OSError:
                note.set("The key could not be saved. Please try again.")
                return
            self._wipe(saved.key)
            page.destroy()
            self._served()
            self.write(f"Key saved: {found.name}{', ' + best if best else ''}.", STRONG)
            self.gemini.set(True)
            self._live_ok = False           # another service is another receiver, so the user is asked again
            self.toggle_gemini(consented=self._allow_live())
            self._free()
        buttons = tk.Frame(page, bg=BG)
        buttons.pack(fill="x")
        self._button(buttons, "Save", save, STRONG)
        self._button(buttons, "Paste", lambda: entry.event_generate("<<Paste>>"))
        self._button(buttons, "Remove key", lambda: (page.destroy(), self.remove_key()))
        self._button(buttons, "Cancel", page.destroy)
        entry.bind("<Return>", save)
        page.bind("<Escape>", lambda _: page.destroy())
        page.lift()
        entry.focus_set()

    def _wipe(self, key):
        """A key does not stay on the clipboard, where any program can read it."""
        try:
            if key and self.root.clipboard_get().strip() == key:
                self.root.clipboard_clear()
        except tk.TclError:
            pass

    def remove_key(self):
        self.gemini.set(False)
        self.toggle_gemini()
        try:
            self._remove_key()
        except OSError:
            self.write("The key could not be removed.", WARN)
            return
        self._served()
        self.write("The key is removed from this PC.", MUTED)

    def find(self):
        self.windows = self._lister.windows()
        self.combo["values"] = [AUTO, *(w.title[:90] for w in self.windows)]

    def select(self, _=None):
        index = self.combo.current()
        self.controller.selected = self.windows[index-1] if index > 0 else None

    def clear(self):
        for child in self.choices.winfo_children():
            child.destroy()
        self.choices.configure(height=1)    # an emptied frame keeps its old size

    def choose(self, number):
        self.clear()
        self.controller.choose(number)

    def answer(self, approved):
        self.clear()
        self.controller.answer(approved)

    def close(self):
        self.controller.halt()
        self.controller.talk(False)
        self.hotkey.close()
        self._esc.close()
        self.overlay.hide()
        self.overlay.ring()
        for server in self._servers:
            server.close()
        self.root.destroy()

    # Events from the worker

    def _poll(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            getattr(self, "_on_" + kind)(value)
        if time.monotonic() - self._ticked > 2:
            self._ticked = time.monotonic()
            self.controller.tick(self.agreed())
        self.root.after(25, self._poll)

    def _on_remind(self, text):
        self.pill.show(focus=False)
        self._on_say("Reminder: " + text)
        winsound.MessageBeep()              # a Windows sound, no voice

    def _on_timed(self, text):
        self.pill.show(focus=False)
        self.write("Scheduled: " + text, MUTED)
        self.send(text)

    def _on_say(self, text):
        self.write(text)
        self.pill.say(text)

    def _on_step(self, text):
        self.write("• " + text, MUTED)
        self.pill.say(text)

    def _on_open(self, _):
        """The shortcut opens the bar and listens at once, and the same shortcut closes both."""
        if self.pill.shown:
            self.leave()
            return
        self.pill.show()
        if self.controller.live is None and self.agreed() and self.service.ears:
            self.flip_talk()

    def _on_spoken(self, text):
        self.send(text, spoken=True)

    def _on_added(self, text):
        self.send(text, spoken=True, more=True)

    def _on_heard_live(self, text):
        self.write("You: " + text, STRONG)
        self.pill.heard(text)

    def _on_partial(self, text):
        """Words while they are being spoken."""
        self.pill.heard(text)
        self.status.set(text if len(text) < 60 else "\u2026" + text[-59:])

    def _on_said_live(self, text):
        self.write("P-Dive: " + text)
        self.pill.say(text)

    def _on_live_ended(self, code):
        self.talk.set(False)
        self._ready_told = False
        self._idle()
        if code == "quiet":
            self.write("LIVE is off, because nobody spoke for 15 minutes.", MUTED)
        elif code in messages.GEMINI or code in messages.RESULTS:
            self.write("LIVE is off. " + self._pick(messages.GEMINI.get(code) or messages.RESULTS[code]), WARN)
        else:
            self.write("LIVE is off.", MUTED)

    def _on_listening(self, on):
        self._show("listening") if on else self._idle()

    def _on_hearing(self, name):
        self.place.set("Microphone: " + name)
        self.write("I hear you on this microphone: " + name, MUTED)

    def _on_faint(self, value):
        """The microphone in use is turned nearly down in Windows. P-Dive does not change that by itself."""
        name, level = value
        text = f"{name} is set to only {level}% in Windows, so your voice is faint. Raise it in Windows Settings > System > Sound."
        self.write(text, WARN)
        self.pill.say(text)

    def _on_level(self, level):
        self.orb.feed(level)
        self.pill.orb.feed(level)

    def _on_mic(self, name):
        self.find_mics()
        self.mics.set(name)

    def _on_state(self, name):
        if name == "working" and not self._shrunk and self.root.state() == "normal":
            self._shrunk = True             # once per goal: this window would cover the work
            self.root.iconify()
            self.pill.show(focus=False)
        elif name == "idle":
            self._shrunk = False
        self._idle() if name == "idle" else self._show(name)
        self.overlay.ring({"working": BLACK, "thinking": BLACK, "downloading": BLACK, "asking": GREY, "waiting": GREY, "paused": GREY}.get(name))

    def _on_heard(self, text):
        self.entry.delete(0, "end")
        self.entry.insert(0, text)

    def _on_window(self, title):
        self.place.set(title if len(title) < 44 else title[:43] + "\u2026")

    def _on_busy(self, busy):
        self._show("working") if busy and self._state in {"idle", "live"} else self._idle() if not busy else None

    def _on_cursor(self, at):
        self.overlay.cursor(*at)

    def _on_highlight(self, box):
        if box and len(box) == 2:           # (box, label)
            self.overlay.show(*box)
        else:
            self.overlay.show(box) if box else self.overlay.hide()

    def _on_options(self, labels):
        self.clear()
        for number, label in enumerate(labels[:6], 1):
            self._button(self.choices, f"[{number}] {label[:52]}", lambda n=number: self.choose(n)).pack_configure(
                side="top", anchor="w", pady=2)

    def _on_suggest(self, goal):
        self.clear()
        self._button(self.choices, goal, lambda: self.send(goal), STRONG)

    def _on_ask(self, question):
        self.clear()
        self.pill.ask(question)
        if question:
            text, sensitive = question
            self.write(text, WARN)
            self._button(self.choices, "Yes", lambda: self.answer(True), STRONG)
            self._button(self.choices, "No", lambda: self.answer(False), PANEL)


def run(log=lambda code, ms, spent=None: None, check=False):
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    root = tk.Tk()
    if check:                   # build the window, then leave without showing it
        root.withdraw()
    else:
        prepare()
    app = App(root, log=log, agreed=None if check else AGREED, speaks=SPEAKS, tasks=SavedTasks(TASKS), later=Later(LATER))
    if check:
        root.after(300, app.close)
    elif not keystore.exists():
        root.after(400, app.ask_key)
    elif app.agreed():                      # everything is set up: only the bar, and the slow import behind it
        if app.service.live:
            threading.Thread(target=lambda: __import__("google.genai.types"), name="pdive-warm", daemon=True).start()
        root.after(100, app.small)
    root.mainloop()
    return 0
