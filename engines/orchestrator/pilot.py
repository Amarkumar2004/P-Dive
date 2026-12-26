"""The Gemini loop: look, ask for the next few steps, check each one, do them, look again."""
from collections import deque
from dataclasses import replace
import itertools
import re
import threading
import time
from urllib.parse import urlsplit

from core import messages
from core.contracts import RequestError
from engines.apps import installed, pc
from engines.browser import visit
from engines.files import FileError
from engines.files.user import FILE_STEPS, Files, Several
from engines.input import ObserveError, idle_seconds
from engines.memory import Later, SavedTasks
from engines.planner import brain, direct
from engines.planner.language import TOKEN, bones, related, tokens, only_asks, wants_action, wants_place
from engines.security import risk

MAX_CALLS, MAX_SECONDS, MAX_PAUSES = 40, 900, 5
ANSWERS = 180                               # seconds in which new words may still answer the question a goal ended with
HANDS = {"takeover", "busy", "not_foreground"}
# What the model is told. Fixed text, so nothing on screen can write here.
RESULTS = {"done": "done", "changed": "not done: the control moved or changed, look again", "covered": "not done: another window covers it",
           "gone": "the window closed", "disabled": "not done: it is disabled", "not_editable": "not done: not a text field",
           "long_field": "not done: this field holds a longer text, which was not touched. Select only the part that must go",
           "not_slider": "not done: that is not a Slider", "stuck": "not done: this slider does not move, try another way",
           "password": "not done: password fields are for the user only", "blocked": "not done: P-Dive never works in this program",
           "human": "not done: a robot check is for the user only. Ask them to do it, with status ask", "unsupported": "not done: not possible", "error": "not done: Windows refused", "timeout": "unknown: the app did not answer"}

UNCHANGED = "nothing changed after the last steps, try another place (give x and y) or another way"
ENDED = "nothing moved: this is the end in that direction. What you did not see on the way is not there, or lies in the other direction"
PRESSED = ("the click was sent, but nothing changed in the visible part. It may have worked: the result can be further up or down, "
           "so scroll there and look. Do not click it again before that")
PRESSED_ONCE = {"Button", "Link", "Menu item"}
TWICE = ("not clicked again yet: you clicked it in the step before. If the goal needs one click, it is done. Click again only if the "
         "goal needs more clicks or the window shows that the first one failed")
AGAIN = "not clicked again: the first click may have worked. Scroll up or down to find its result, or give done if that is all"
PARTIAL = "the window shows only a part of its content. Reply act now: a scroll step with the name you look for in \"text\", a search or another way"
NO_FILE = "no download has started: nothing new is in Downloads. Look for the real download button, or say what stands in the way"
LOADING_GOAL = re.compile(r"\bdownload\s*(k(a)?r(o|do|na|ke|wa\w*|)?\b|ho\s+ja|kij|do\b|it\b|this|the\b|a\b)|^\W*download\b(?!\W*(folder|wal))|डाउनलोड\s*(कर|हो|दो|की)", re.I)
NOTHING_DONE = "no step has been done for this goal yet. If it was a question use answer, if it asks for something do it now"
MOVED = "not moved again: you set it a moment ago and that worked. Give done if the goal is reached. Set it again only if the goal needs another level"
LEAVES = "not done: the address bar would leave this site. Use the site's own search field"
ADDRESS = re.compile(r"address and search|address bar|search or enter|search google or", re.I)
WHOLE = "not done: that button closes the whole window with all tabs. For one tab use the key ctrl+w"
FINDING = re.compile(r"search|khoj|dhoo?nd|\bfind\b|\bplay\b|chala|baja|सर्च|खोज|ढूँ?ढ|ढूंढ|चला|बजा", re.I)
_NOW = r"(abhi |अभी |please |zara |ज़रा |जरा |batao |बताओ |what is |what s |whats |the |kitna |kitne |kitni |कितना |कितने |कितनी )*"
_IS = r"( (abhi|kya|kitna|kitne|kitni|hua|hue|hui|ho|raha|rahi|gaya|gaye|hai|hain|is|it|left|now|batao|bataiye|bacha|bachi|baki|baje|baj|अभी|क्या|कितना|कितने|कितनी|हुआ|हुए|हुई|हो|रहा|रही|गया|गए|है|हैं|बताओ|बताइए|बचा|बची|बाकी|बजे))*"
ASKED = {"time": re.compile(_NOW + r"(time|samay|baje|टाइम|समय|बजे)" + _IS), "battery": re.compile(_NOW + r"(battery|बैटरी)" + _IS)}
TROUBLE = re.compile(r"error|fail|invalid|incorrect|wrong|denied|not found|required|warning|are you sure|confirm|try again|captcha|robot|sign in|log in|"
                     r"गलत|त्रुटि|विफल|पुष्टि", re.I)
JUST_SCROLL = re.compile(r"((thoda|thodi|aur|list|page|screen|ko|me|mein|the|a|little|bit|scroll|down|up|neeche|niche|upar|oopar|kar|karo|kijiye|do|jao|please|"
                         r"थोड़ा|थोडा|और|लिस्ट|पेज|स्क्रीन|को|में|स्क्रॉल|डाउन|अप|नीचे|ऊपर|कर|करो|कीजिए|दो|जाओ)( |$))+", re.I)
CLOCK = re.compile(r"remind|yaad dila|रिमाइंड|याद दिला|subah|shaam|raat|सुबह|शाम|रात|\btime\b|\bdate\b|samay|\bbaj[ae]\b|tar[ie]+kh|\bdin\b|\bday\b|month|mahina|batter|charg|टाइम|समय|बजे|बजा|तारीख|दिन|महीना|बैटरी|चार्ज", re.I)
PLAY = re.compile(r"\bplay\b|chala|baja|चला|बजा", re.I)
NOT_PLAY = re.compile(r"\bpause\b|\bstop\b|band|\brok|volume|awa+z|बंद|रोक|वॉल्यूम|आवाज", re.I)
HOLDS = "done: the field now holds exactly this text and nothing else"
NOT_SENT = "done, but nothing is searched yet: press the key enter now, do not pick a suggestion"
PLAYER = re.compile(r"spotify|vlc|music|gaana|jiosaavn|wynk|media player", re.I)
NAMED = re.compile(r"you ?tube|यू ?ट्यू?ब", re.I)
RESULTS_OF = re.compile(r"^\(\d+\+?\) |\s*[-–] YouTube\b.*$")
LENGTH = re.compile(r"\d+ (hours?|minutes?|seconds?|घंटे|घंटा|मिनट|सेकंड)$", re.I)
LIVE_NOW = re.compile(r"[\d.,]+ ?(k|m|lakh|हज़ार|लाख)? (watching|दर्शक|लोग देख रहे)", re.I)
MIX = re.compile(r"(mix|मिक्स) \S+ \S", re.I)      # "Mix • Lofi hip hop"
PAID = re.compile(r"(sponsored|ad|प्रायोजित|विज्ञापन)\b", re.I)
PAUSE = re.compile(r"(pause|रोकें|रुकें)\b", re.I)
FILLING = re.compile(r"gaan[ae]|gan[ae]|songs?|video|music|गाना|गाने|सॉन्ग|वीडियो|म्यूजिक", re.I)
CHROME = re.compile(r"Google Chrome$")
EDITORS = re.compile(r"notepad|word|excel|powerpoint|paint|file explorer", re.I)      # a new sheet is meant, not what lies open there
FRESH = re.compile(r"\b(new|naya|nayi|nai|another|dusr[aie]|doosr[aie])( \w+){0,2} window|(नया|नई|नयी|न्यू|दूसर[ाीे])( \S+){0,2} (विंडो|विन्डो)", re.I)
SLOW_START = "it was started and is still loading. Do not open it again: use wait, then look"
BROWSER = re.compile(r"(Microsoft\W* Edge|Google Chrome|Mozilla Firefox|Brave|Opera|Vivaldi)$")
LOADING = re.compile(r"(Untitled|New tab|about:blank|https?://|[\w-]+(\.[\w-]+)+(/|\s-\s))", re.I)     # not a page title yet
SIMPLE = {"open_app", "switch", "scroll", "set", *FILE_STEPS, "undo_file", "copy_text", "window", "system", "save_task", "forget_task", "later", "remind", "cancel_later",
          "remember"}
FOUND = "done: it is visible now. Look and go on"
NOT_FOUND = ("not found: scrolled a long way in both directions and no control has this name. It may be written differently, be in another place, or only in "
             "the picture. Use a search field if there is one")
ABSENT = ("not there: the list was searched from one end to the other and this name is not in it. Do not search for it again. "
          "Do what else the goal asks, then tell the user that it is not there")
NO_FIELD = "not typed: the keyboard focus is on a button or link of this page, not in a field. If the field you mean is not listed, this may be the wrong window"
PRESSING = re.compile(r"dab|click|press|enter|search|khoj|dhoo?nd|save|bhej|send|submit|\bok\b|दबा|क्लिक|सर्च|खोज|ढू|सेव|भेज|एंटर", re.I)
MORE_WORK = re.compile(r"[,;\n]|\.\s|\b(aur|and|phir|fir|then|baad|after|also|bhi|sab|sabhi|saare|har|all|each|every|dono|both|kholo|open|band|close|copy|select)\b|और|फिर|बाद|भी|सब|सारे|हर|दोनों|खोल|बंद", re.I)
LEFT = "not done yet: another window is in front now. Look at it and give them again with its ids"
NO_WINDOW = "not done: no open window was found by this name, neither by its title nor by what it shows. Try another word that the window shows"
GENERIC = re.compile(r"\b(the|window|page|tab|app|site|website|screen|wal[aie]|par|me|ka|ki|ke)\b|विंडो|पेज|वाल[ाीे]", re.I)
OWN = {*SIMPLE, "wait_download"} - {"open_app", "switch", "scroll", "set"}      # done by P-Dive itself, see _own
OUTSIDE = {"open_app", "open_url", "switch", "wait", "point", *OWN}             # these need no window
# For the model, about files. It never gets a name: those are shown to the user.
FILED = {"several": "not done: several fit, and the user sees their names now. Ask which one with status ask, or give folder/name",
         "file_missing": "not done: no such file there. Try only its name as the user said it, in Latin letters and not translated, or fewer words of it. If that fails too, ask for the exact name. Never take something else instead",
         "source_missing": "not done: the folder in \"text\" is not there. Give only the name of the file, or another folder",
         "folder_missing": "not done: no such folder. Give the full place, such as Documents/Bills",
         "outside_folder": "not done: P-Dive does not touch this place", "need_folder": "not done: with * give the folder too, such as Downloads/*.pdf",
         "too_many": "not done: too many files at once", "file_exists": "not done: that name is there already",
         "file_locked": "not done: Windows refused, perhaps the file is open in a program", "bad_name": "not done: that name is not possible for this file",
         "into_itself": "not done: a folder can not go into itself", "already_there": "it is in that folder already", "not_zip": "not done: not a zip file",
         "zip_password": "not done: this zip needs a password, which the user must type", "disk_full": "not done: not enough space on the disk",
         "no_undo": "not done: there is nothing to take back, or it was changed since", "need_target": "not done: give the folder in \"to\""}
STILL_OPEN = "the window is still open: it may ask whether to save. Look at it"


class Pilot:
    """ask(text, sensitive) -> bool may block. settings has .each_step, .pictures, .allow_actions, .slow and .wishes."""

    def __init__(self, desktop, stop, armed, ask, emit, settings, *, resolve=installed.resolve, browse=visit,
                 idle=idle_seconds, clock=time.monotonic, settle=.2, files=None, computer=None, tasks=None, later=None):
        self.desktop, self.stop, self.armed, self.ask, self.emit, self.settings = desktop, stop, armed, ask, emit, settings
        self._resolve, self._browse, self._idle, self._clock, self._settle = resolve, browse, idle, clock, settle
        self._app = installed.here if resolve is installed.resolve else lambda name: (resolve(name) or (None,))[0]
        self.memory, self._notes, self._lock = deque(maxlen=6), [], threading.Lock()
        self.files, self.tasks = files or Files(), tasks or SavedTasks()
        self.later = later or Later()
        self._computer = computer or pc.PC(getattr(desktop, "run", None), self.files.folders)
        self.spent = {}
        self._had, self._waited = {}, 0.0   # what was in Downloads before this goal, and seconds spent waiting for one
        self.window, self._pending, self._field = None, "", None
        self._pending_at = 0.0              # when that question was asked
        self._doubt, self._worked, self._scrolled, self._went = None, False, False, False
        self._level = None                  # where the last slider ended up
        self._fresh_buttons()
        self._solid, self.fresh = True, []  # the bar takes clicks until told otherwise
        self.own_esc = 0.0                  # until when an Esc press may be P-Dive's own

    # Called from any thread

    def steer(self, text):
        """New words from the user during a goal. The steps still waiting are dropped and planned again."""
        with self._lock:
            self._notes.append(text)

    def late(self):
        """The words that no goal has used. They are gone from here with this."""
        with self._lock:
            late, self._notes = self._notes, []
        return late

    def whole(self, text):
        """Is it an order that needs no other words, such as "YouTube kholo"? Nothing slow is asked for it."""
        return direct.alone(text, self._app)

    def forget_question(self):
        self._pending = ""

    def forget(self):
        self.memory.clear()
        self._pending = ""

    # Worker thread

    def _answered(self, text, said):
        """The goal for these words: with the question before them, if they answer it. said: when, if that was before now."""
        if not self._pending or said is not None and said <= self._pending_at:
            return text                     # that question stays open
        before, self._pending = self._pending, ""
        if self._clock() - self._pending_at > ANSWERS or self.whole(text) and not related(text, before.rsplit("\n", 1)[-1]):
            return text                     # a request of its own
        return f"{before}\nUser: {text}"

    def run(self, model, text, language, window=None, said=None):
        """Work until the goal is done. Returns (code, last sentence)."""
        self.language, self.model = language, model
        goal = self._answered(text, said)
        self._fresh_buttons()
        self._doubt = self._field = None
        self._read_back = self._exact = False
        self.spent = dict.fromkeys(("model_ms", "asked_ms", "look_ms", "calls", "steps"), 0)
        self._absent = set()                # names that are surely not in this window
        self._had, self._waited = self.files.downloads(), 0.0
        self.files.begin()
        self.goal, self.window, self.history, self.seen, self.pauses = goal, window or self._front(), [], [], 0
        try:
            code, say = not self._notes and self._known_here() or self._loop()
        except RequestError as exc:
            code = exc.code if exc.code in messages.GEMINI else "provider"
            say = messages.pick(messages.GEMINI[code], language)
            self.emit("say", say)
        self.memory.append({"goal": text[:300], "result": say[:300] if code in {"ok", "question"} else code})
        if code == "question":
            self._pending, self._pending_at = f"{goal}\nAssistant asked: {say}", self._clock()
        return code, say

    def _known_here(self):
        """Goals that need no model: the time, the battery, and opening things."""
        return self._fact() or self._direct() or self._inside()

    def _direct(self):
        """Open an app, a site, a new tab or a search at once. None: the model does it, or what is left of it."""
        if not self.settings.allow_actions or self.settings.each_step or "\n" in self.goal or self.tasks.words(self.goal):
            return None
        acts, complete = direct.read(self.goal, lambda name: (self._resolve(name) or (None,))[0])
        front = self._front()
        if not acts or acts[-1].play and front and PLAYER.search(front.title) and not NAMED.search(self.goal):
            return None                     # a music program is in front, so the song may be meant for that
        if not self.armed():
            return self._tell("no_stop")
        if not complete and any(a.name == "YouTube" for a in acts) and front and "YouTube" in front.title and BROWSER.search(front.title):
            return self._search_here(acts[-1].play) if acts[-1].play else None      # the page is there already
        self._working()
        shown, slow = [], False
        for act in acts:
            if self.stop.is_set():
                return self._tell("stopped")
            line = f"open {act.name}"
            self.emit("step", self._words(brain.Step("open_url" if act.kind == "url" else "open_app", text=act.name), "", ""))
            code = {"app": self._open_app, "url": self._open_page, "tab": self._open_tab}[act.kind](act.text)
            if code == "stopped":
                return self._tell("stopped")
            if code == "timeout" and act.kind == "url" and (page := next((w for w in self.desktop.windows() if BROWSER.search(w.title)), None)):
                self.window, code = page, "done"            # the browser took it, only its title did not change
            if code not in {"done", "told"}:        # let the model find another way
                self._note(line, RESULTS.get(code, RESULTS["error"]))
                return None
            if code == "done":
                self._note(line, "done, it is open now. Do not open it again")
            slow = slow or code == "told"
            shown.append(act.name)
        if acts[-1].play:
            return self._play(acts[-1].play)
        if not complete:
            self.stop.wait(self._settle*6)  # a page needs a moment before the model looks
            return None
        say = messages.pick(messages.STARTING if slow else messages.OPENED, self.language).format(", ".join(dict.fromkeys(shown)))
        self.emit("say", say)
        return "ok", say

    def _search_here(self, words):
        """In the YouTube tab that is in front, so that what plays there ends."""
        view = self._look()
        fields = [t for t in view.observation.targets if t.editable and not ADDRESS.search(t.label) and re.match(r"search|खोज", t.label, re.I)] if view else []
        if len(fields) != 1:
            return None
        self._worked = False
        ended = self._act(view, [brain.Step("type", ref=fields[0].ref, text=words, what=fields[0].label)])
        return self._tell(ended) if ended else self._play(words) if self._worked else None

    def _play(self, words):
        """Open the first video of the results that fits the words. None: the model goes on from what is there."""
        plain = lambda text: " ".join(tokens(text))
        end, view, video, there = self._clock() + self._settle*25, None, None, False
        while video is None and self._clock() < end:
            view = self._look()
            if view and plain(RESULTS_OF.sub("", BROWSER.sub("", view.window.title))) == plain(words):
                video = self._video(view, words)
                if not there and len(view.observation.targets) > 30:        # the list is drawn. A short time more, then the model
                    there, end = True, min(end, self._clock() + self._settle*6)
            if video is None and self.stop.wait(self._settle):
                return self._tell("stopped")
        if video is None:
            return None
        found, self._worked = view.window.title, False
        ended = self._act(view, [brain.Step("click", ref=video.ref, what=video.label)])
        if ended:
            return self._tell(ended)
        begun = self._clock()
        while self._worked and self._clock() - begun < self._settle*30:
            view = self._look()
            if view and view.window.title != found and any(t.role == "Button" and PAUSE.match(t.label) for t in view.observation.targets):
                say = messages.pick(messages.PLAYING, self.language)
                self.emit("say", say)
                return "ok", say
            if self.stop.wait(self._settle):
                return self._tell("stopped")
        return None                         # an advertisement, a question or a slow page: the model looks

    @staticmethod
    def _video(view, words):
        """A link with a length at its end is a video, and so are a mix and what is live now. Advertisements are left out, and most
        of the words must be in its name."""
        targets, wanted = view.observation.targets, [w for w in tokens(words) if not FILLING.fullmatch(w)]
        live = lambda n: any(LIVE_NOW.match(t.label) for t in itertools.takewhile(lambda t: t.role != "Link", targets[n+1:n+5]))
        videos = [n for n, t in enumerate(targets) if t.role == "Link" and t.enabled is not False and not t.suspicious
                  and (LENGTH.search(t.label) or MIX.match(t.label) or live(n))]
        for n, after in zip(videos, [*videos[1:], len(targets)]):
            if any(PAID.match(t.label) for t in targets[n+1:after]):
                continue
            label, there = bones(targets[n].label), set(tokens(targets[n].label))
            if sum(w in there or len(bones(w)) > 1 and bones(w) in label for w in wanted)*2 >= len(wanted):
                return targets[n]
        return None

    def _inside(self):
        """A short order for the window in front, such as "neeche scroll karo", "tab band karo" or "Next dabao"."""
        if self.history or not self.settings.allow_actions or self.settings.each_step or "\n" in self.goal or self.tasks.words(self.goal):
            return None
        order = direct.inside(self.goal) or self._closing()
        if order is None or order.web and not (self.window and BROWSER.search(self.window.title)):
            return None
        view = None if order.kind in {"window", "system"} else self._look()
        step = brain.Step(order.kind, text=order.text, amount=order.amount, into=order.where) if order.kind in {"window", "system"} else view and self._as_step(order, view)
        if not step:
            return None                     # the model finds out what is meant
        self._worked = False
        ended = self._act(view, [step])
        if ended:
            return self._tell(ended)
        if not self._worked:
            return None                     # why is in the history
        if order.kind == "type" and not self._read_back:
            return None                     # nobody has seen yet that the words are there
        if order.kind in {"press", "scroll"}:
            self.stop.wait(self._settle*2)
            after = self._look()
            if self.desktop.same(view, after):
                if order.kind == "press":
                    self._silent = self._clicked
                    self._unsure.add(self._clicked)
                self._note("look at the window", PRESSED if order.kind == "press" else ENDED)
                return None
            if order.kind == "press" and not self._shows(view, after):
                return None                 # another window, or a warning: the model reads it
        say = messages.pick(messages.KEYED, self.language).format(step.key.title()) if step.do == "key" else messages.pick(messages.FINISHED, self.language)
        self.emit("say", say)
        return "ok", say

    def _closing(self):
        """Closing a program by its name, if it has one window or one of them is in front. It asks by itself about what is not saved. A
        browser holds many things, so the model finds out what is meant."""
        name = direct.closes(self.goal)
        app = name and self._app(name)
        if not app or BROWSER.search(app):
            return None
        plain = lambda text: " ".join(TOKEN.findall(text.casefold()))
        there = [w for w in [*self.desktop.windows(), *self._folded()]
                 if f" {plain(w.title)}".endswith(f" {plain(app)}") and not BROWSER.search(w.title) and not risk.private(w.title)]
        if self.window and any(w.token == self.window.token for w in there):
            return direct.Inside("window", "close")
        return direct.Inside("window", "close", where=there[0].title) if len(there) == 1 else None

    def _as_step(self, order, view):
        """The step for an order, if this window has exactly one thing that fits."""
        targets = [t for t in view.observation.targets if t.label and t.enabled is not False and not t.suspicious]
        plain = lambda text: " ".join(tokens(text))
        if order.kind == "key":
            return brain.Step("key", key=order.text)
        if order.kind == "scroll":
            return brain.Step("scroll", direction=order.text, amount=order.amount)
        if order.kind == "type":
            fields = [t for t in targets if (t.editable or t.role == "Text field") and not brain.is_page(t, view) and not ADDRESS.search(t.label)]
            if order.where:
                named = [t for t in fields if plain(order.where) == plain(t.label)] or [t for t in fields if f" {plain(order.where)} " in f" {plain(t.label)} "]
                return brain.Step("type", ref=named[0].ref, text=order.text, what=named[0].label) if len(named) == 1 else None
            focus = self.desktop.under(view.window)
            return brain.Step("type", text=order.text) if focus and not focus["password"] and focus["type"] in {"Text field", "Document"} else None
        pressed = [t for t in targets if t.role in PRESSED_ONCE | {"Tab"}]
        if order.text in {"play", "pause"}:
            fits = [t for t in pressed if t.role == "Button" and re.match({"play": r"(play|चलाएं|चलाएँ)( \(|$)", "pause": r"(pause|रोकें|रुकें)( \(|$)"}[order.text], t.label, re.I)]
        else:
            fits = [t for t in pressed if plain(t.label) == plain(order.text)] or [t for t in pressed if len(bones(order.text)) > 2 and bones(t.label) == bones(order.text)]
        return brain.Step("click", ref=fits[0].ref, what=fits[0].label) if len(fits) == 1 else None

    def _fact(self):
        asked = next((kind for kind, words in ASKED.items() if words.fullmatch(" ".join(TOKEN.findall(self.goal.casefold())))), None)
        fact = pc.facts().get(asked) if asked else None
        if not fact:
            return None
        self.emit("say", fact)
        return "ok", fact

    @property
    def words(self):
        """All that the user said for this goal. What is on the screen never counts as that."""
        said = " ".join([self.goal, *self.seen])
        return f"{said} {self.tasks.words(said)}"

    def started_downloads(self):
        """What was in Downloads before the goal, if something is still on its way there. For telling the user later."""
        return self._had if self.files.downloading(self._had)[1] is not None else None

    def _fresh_buttons(self):
        """Names of buttons: of the last step, pressed without a visible result, ever so, and pressed twice on purpose."""
        self._clicked, self._silent, self._unsure, self._repeat = "", "", set(), set()
        self._moved = {}                    # slider -> asked about a second move

    def _front(self):
        return next((w for w in self.desktop.windows() if not risk.private(w.title)), None)

    def _note(self, step, result):
        self.history.append({"step": step, "result": result})

    def _tell(self, code):
        say = messages.pick(messages.GEMINI.get(code) or messages.RESULTS.get(code) or messages.RESULTS["error"], self.language)
        self.emit("say", say)
        return code, say

    def _look(self):
        if self.window is None:
            return None
        current = next((w for w in self.desktop.windows() if w.token == self.window.token), self.window)
        self.window = current               # the title may have changed
        if risk.private(current.title):
            self._note("look at the window", "this window is private, P-Dive does not read it")
            self.emit("say", messages.pick(messages.PRIVATE, self.language))
            return None
        self.emit("window", current.title)
        begun = time.monotonic()
        try:
            return self.desktop.look(current, self.settings.pictures)
        except ObserveError as exc:
            self._note("look at the window", exc.code)
            if exc.code == "window_gone":
                self.window = None
            return None
        finally:
            self.spent["look_ms"] += (time.monotonic() - begun)*1000

    def _loaded(self, last, view):
        """A web page needs a moment. Looking too early makes the model open it again."""
        if not view or not last or not BROWSER.search(view.window.title):
            return view
        begun, title = self._clock(), last.window.title
        if not self._went and view.window.title == title:
            return view
        while (waited := self._clock() - begun) < self._settle*15:
            changed = view.window.title != title or not self.desktop.same(last, view)
            if not changed and waited > self._settle*8:
                break
            if self.stop.wait(self._settle*1.5):
                break
            before, view = view, self._look()
            if view is None:
                return None
            counts = [len(v.observation.targets) for v in (before, view)]
            if changed and not LOADING.match(view.window.title) and abs(counts[0]-counts[1]) <= max(counts)//10:
                break
        return view

    @staticmethod
    def _new(last, view):
        """Labels that were not there before the last steps. Screen text, so it is data for the model."""
        if last is None or view is None:
            return []
        old = {(t.role, t.label) for t in last.observation.targets}
        return [f"{t.role}: {t.label}" for t in view.observation.targets
                if t.label and not t.suspicious and (t.role, t.label) not in old][:12]

    def _think(self, view):
        """Wait for the model, but let Stop end the wait. None means stopped."""
        with self._lock:
            if self._notes:
                self._fresh_buttons()       # what the user says now may well be: press it again
            self.seen += self._notes
            self._notes.clear()
        title = self.window.title if self.window and view else ""
        wanted, refs = brain.request(self.goal, self.history, title, view, notes=self.seen, memory=self.memory,
                                     wishes=self.settings.wishes, fresh=self.fresh if view else (),
                                     language=self.language, now=pc.facts() if CLOCK.search(self.goal) else None, saved=self.tasks.all)
        box = []

        def call():
            try:
                box.append(self.model.decide(brain.RULES, wanted, brain.SCHEMA, view.picture if view else None))
            except RequestError as exc:
                box.append(exc)
            except Exception:
                box.append(RequestError("provider"))
        thread = threading.Thread(target=call, name="pdive-gemini", daemon=True)
        self.emit("state", "thinking")
        begun, self.spent["calls"] = time.monotonic(), self.spent["calls"] + 1
        thread.start()
        while thread.is_alive():
            if self.stop.wait(.03):
                return None
        self.spent["model_ms"] += (time.monotonic() - begun)*1000
        if isinstance(box[0], RequestError):
            raise box[0]
        return brain.parse(box[0], refs)

    def _loop(self):
        started, bad, crowded, limited, view, moved, still = self._clock(), 0, 0, 0, None, False, 0
        doubted, mute, empty, acted, searched = 0, 0, 0, any(h["result"].startswith("done") for h in self.history), False
        before, finish = None, ""
        for _ in range(MAX_CALLS):
            if self.stop.is_set():
                return self._tell("stopped")
            if self._clock() - started - self._waited > MAX_SECONDS:
                break
            last, view = view, self._look()
            if moved and self.desktop.same(last, view) and not self.stop.wait(self._settle*1.5):
                view = self._look()         # a slow app may still be drawing
            view = self._loaded(last, view) if moved else view
            self.fresh = self._new(last, view) if moved else []
            still = still + 1 if moved and self.desktop.same(last, view) else 0
            if still > 4:
                return self._tell("stuck")
            if finish and not still and self._shows(last, view):
                return "ok", finish         # its last step had a visible result, so it need not look again
            finish = ""
            if moved and still and not (self.history and self.history[-1]["result"] == ABSENT):
                if self._clicked:
                    self._silent = self._clicked
                    self._unsure.add(self._clicked)
                self._note("look at the window", ENDED if self._scrolled else PRESSED if self._clicked else UNCHANGED)
            elif moved:
                self._silent = ""
            moved = False
            try:
                reply = self._think(view)
            except RequestError as exc:
                if exc.code == "overloaded" and crowded < 4:    # Google refused before doing anything
                    crowded += 1
                    if self.stop.wait(self._settle*7*crowded):
                        return self._tell("stopped")
                    continue
                if exc.code == "quota" and limited < 2:         # the free tier counts requests per minute
                    limited += 1
                    self.emit("say", messages.pick(messages.LIMITED, self.language))
                    self.emit("state", "waiting")
                    if self.stop.wait(self._settle*155):
                        return self._tell("stopped")
                    continue
                bad += 1
                if exc.code != "bad_reply" or bad > 2:
                    raise
                self._note("reply", "not usable: follow the format exactly and use only listed ids")
                continue
            crowded = 0
            if reply is None or self.stop.is_set():
                return self._tell("stopped")
            if self._notes:
                continue                    # the user spoke while the model was thinking, so this answer is too old
            if reply.say:
                self.emit("say", reply.say)
            doubt = self._doubtful(reply, acted, bool(view))
            if doubt and doubted < (2 if doubt == PARTIAL and not searched else 1):
                doubted += 1                # models sometimes give up or claim success too early. Ask once more
                self._note("your reply", "not accepted: " + doubt)
                continue
            if self._silent_player(view, reply) and mute < 2:
                mute += 1
                self._note("your reply", "not accepted: nothing plays yet, there is no Pause button. Open a fitting video, or press Play")
                continue
            if view:                        # the same as pressing the button, but Windows says at once whether it worked
                reply = replace(reply, steps=tuple(self._title_button(view, s) for s in reply.steps))
            did = [(s.do, brain.said(s.what), s.text, s.key) for s in reply.steps]
            if (reply.last or reply.status == "done") and acted and empty < 2 and LOADING_GOAL.search(self.goal) and not self._arriving():
                if not reply.steps:
                    empty += 1
                    self._note("your reply", "not accepted: " + NO_FILE)
                    continue
                reply, before = replace(reply, status="act"), None      # do it, then look whether a file really comes
            if reply.last and did == before:
                return "ok", reply.say      # it only repeats what was just done
            searched = searched or any(s.do in {"scroll", "type"} for s in reply.steps)
            if reply.status != "act":
                if reply.steps and view:
                    self._act(view, reply.steps)
                return ("question" if reply.status == "ask" else "ok"), reply.say
            self._worked = False
            ended, acted = self._act(view, reply.steps), True
            moved = any(s.do not in OWN or s.do in {"window", "open_file", "show_file"} for s in reply.steps)     # the rest changes no window
            before = did if self._worked else None
            if ended is None and reply.last and self._worked and (len(reply.steps) == 1 and reply.steps[0].do in SIMPLE
                                                                  or all(s.do in OWN and s.do != "wait_download" for s in reply.steps)):
                return "ok", reply.say      # Windows itself showed that it worked, so no second look is needed
            if ended is None and self._worked and self._read_back and reply.steps[-1].do == "type" and not PRESSING.search(self.goal) \
                    and (reply.last or self._only_typing(view, reply)):
                return "ok", reply.say      # the field was read back and holds exactly this text
            if ended is None and (reply.last or self._only_scroll(reply)) and self._worked and self._field_free(reply):
                finish = reply.say or messages.pick(messages.FINISHED, self.language)
            if ended is None and all(s.do == "point" for s in reply.steps):
                return "ok", reply.say      # shown to the user, whose turn it is now
            if ended:
                return self._tell(ended) if ended != "proposed" else ("ok", reply.say)
        return self._tell("step_limit")

    def _only_typing(self, view, reply):
        """The whole goal is one line such as "Name me Ravi likho", and this step did it. Models often want to look again, which adds nothing."""
        goal, step = self.goal.casefold(), reply.steps[0]
        label = view.observation.get(step.ref).label.casefold() if step.ref else ""
        return len(reply.steps) == 1 and not self._notes and len(goal.split()) <= 12 and not MORE_WORK.search(goal.replace(step.text.casefold(), " ", 1)) \
            and step.text.casefold() in goal and bool(label) and label in goal

    @staticmethod
    def _shows(last, view):
        """Did the last step of the work change something that can be named, and is nothing wrong or asked?"""
        if last is None or view is None or last.window.token != view.window.token:
            return False
        rows = lambda v: {(t.role, t.label) for t in v.observation.targets}
        old, new = rows(last), rows(view)
        return (old != new or last.window.title != view.window.title) and not any(TROUBLE.search(label) for _, label in new - old)

    def _field_free(self, reply):
        """Not after typing alone, which may still need enter, and not when a file has to come from the web."""
        return reply.steps[-1].do in {"click", "double_click", "key", "scroll"} and not LOADING_GOAL.search(self.goal) and not risk.SENSITIVE.search(self.goal)

    def _only_scroll(self, reply):
        """"Neeche scroll karo" is done with one scroll, also if the model would like to go on."""
        return len(reply.steps) == 1 and reply.steps[0].do == "scroll" and not reply.steps[0].text and bool(JUST_SCROLL.fullmatch(
            " ".join(TOKEN.findall(self.goal.casefold()))))

    def _doubtful(self, reply, acted, seen):
        """Why a reply that would end the goal should not be believed yet, or None."""
        if reply.status == "cannot":
            if self._absent:
                return None                 # it looked everywhere
            if self.history and self.history[-1]["result"] in FILED.values():
                return "try the name once more as the user said it, then ask them for the exact name"
            return PARTIAL
        if reply.steps or acted and reply.status != "answer":
            return None
        if seen and wants_place(self.goal) and (reply.status == "answer" or reply.status == "done" and only_asks(self.goal)):
            return "the user wants to see the place. Add one point step"
        claimed = reply.status == "done" and not only_asks(self.goal) or reply.status == "answer" and wants_action(self.goal)
        return NOTHING_DONE if claimed and not acted else None

    # Doing the steps

    def _name(self, view, step):
        """(name, type) of what a step will reach, according to Windows."""
        if step.ref:
            t = view.observation.get(step.ref)
            return t.label, t.role
        if step.do in {"click", "double_click", "right_click", "drag"} and step.at and view:
            found = self.desktop.under(view.window, view.point(*step.at))
            return (found["name"], found["type"]) if found and not found["password"] else ("", "")
        if step.do in {"key", "type"} and view:
            found = self.desktop.under(view.window)
            return (found["name"], found["type"]) if found and not found["password"] else ("", "")
        return "", ""

    @staticmethod
    def _elsewhere(step, name, role):
        """The place from the picture belongs to a control with quite another name than the model wrote."""
        if step.ref or not step.at or not step.what or role not in {"Button", "Link", "Menu item", "Tab", "Checkbox", "Radio button"}:
            return False
        words = lambda text: set(re.findall(r"\w+", text.casefold())) - {"button", "link", "tab", "icon"}
        return bool(words(name)) and not words(name) & words(step.what)

    @staticmethod
    def _mixed_up(view, step):
        """The model named one control but gave the number of another."""
        if not step.ref or not step.what:
            return False
        said = brain.named(step.what, {t.label.casefold() for t in view.observation.targets if t.label})
        return said is not None and view.observation.get(step.ref).label.casefold() != said

    @staticmethod
    def _contradicts(view, step):
        """The model wrote: Button "Add 22", but its number belongs to Add 4, and no control is called Add 22."""
        if not step.ref or not (called := brain.called(step.what)):
            return False
        if not brain.ROLE.match(step.what.casefold()) and not re.search(r"\d", called):
            return False                    # "the first add button" only describes it
        words = lambda text: set(re.findall(r"\w+", text.casefold()))
        mine, real = words(called), words(view.observation.get(step.ref).label)
        return bool(mine and real) and not (mine <= real or real <= mine)

    def _title_button(self, view, step):
        t = view.observation.get(step.ref) if step.ref and step.do == "click" else None
        (x, y, width, height), (left, top, across, _) = t.box if t else (0, 0, 0, 0), view.observation.bounds
        if not t or t.role != "Button" or y + height/2 >= top + 45:
            return step
        how = t.label.lower() if t.label in {"Minimize", "Maximize"} else None
        # New programs call it "Close Calculator". A tab has such a button too, but not in the corner. Unasked it stays a click, with its
        # question, and so it does in a browser, where it closes every tab.
        if (t.label in {"Close", f"Close {view.window.title}"} and x + width > left + across - 25 and risk.CLOSING.search(self.words)
                and not BROWSER.search(view.window.title)):
            how = "close"
        return replace(step, do="window", ref=None, spot=None, text=how, into="") if how else step

    def _arriving(self):
        """Is something new in Downloads, or on its way? A browser needs a moment to begin."""
        for _ in range(12):
            fresh, going = self.files.downloading(self._had)
            if fresh or going is not None:
                return True
            if self.stop.wait(self._settle):
                break
        return False

    def _by_label(self, view, step):
        """Models keep using a number from an earlier look. If exactly one control has the label they wrote, that is the one."""
        if not step.ref and step.at and step.do in {"click", "type"}:
            return self._by_place(view, step)
        if not self._mixed_up(view, step):
            words = lambda text: set(re.findall(r"\w+", text.casefold()))
            if step.ref and step.spot and step.do == "click" and words(step.what) and not words(step.what) & words(view.observation.get(step.ref).label):
                return self._by_place(view, replace(step, ref=None, at=step.spot))     # its id is of something else, so the place counts
            return step
        targets = [t for t in view.observation.targets if t.label and not t.suspicious]
        said = brain.named(step.what, {t.label.casefold() for t in targets})
        same = [t for t in targets if t.label.casefold() == said]
        same = [t for t in same if t.role != "Text"] or same        # a field and its caption often share one name
        return replace(step, ref=same[0].ref) if len(same) == 1 else step

    @staticmethod
    def _by_place(view, step):
        """A number is surer than a place, and may not need the mouse. For a click the name must fit too."""
        x, y = view.point(*step.at)
        words = lambda text: set(re.findall(r"\w+", text.casefold()))
        fits = [t for t in view.observation.targets if not t.suspicious
                and t.box[0] <= x <= t.box[0]+t.box[2] and t.box[1] <= y <= t.box[1]+t.box[3]
                and (t.editable if step.do == "type" else t.role in PRESSED_ONCE | {"Checkbox", "Radio button", "Tab", "Dropdown"}
                     and words(t.label) and words(t.label) <= words(step.what))]
        best = min(fits, key=lambda t: t.box[2]*t.box[3], default=None)
        return replace(step, ref=best.ref, at=None) if best else step

    def _whole_window(self, view, step):
        """The goal is about a tab, but this button in the title bar closes everything."""
        if step.do != "click" or not view or not BROWSER.search(view.window.title) or not re.search(r"\btabs?\b|टैब", self.goal, re.I):
            return False
        left, top, w, h = view.observation.bounds
        target = view.observation.get(step.ref) if step.ref else None
        x, y = target.center if target else view.point(*step.at)
        return x > left + w - 60 and y < top + 50 and (target is None or bool(re.match(r"close|बंद", target.label, re.I)))

    @staticmethod
    def _typable(view, step):
        """Typing aimed at something that takes no text: the page's own search field is meant, if there is just one."""
        if step.do != "type" or not step.ref or view.observation.get(step.ref).editable:
            return step
        wanted = [t for t in view.observation.targets if t.editable and t.enabled is not False
                  and re.search(r"search|खोज", t.label, re.I) and not ADDRESS.search(t.label)]
        return replace(step, ref=wanted[0].ref) if len(wanted) == 1 and re.search(r"search|खोज", step.what, re.I) else step

    def _searched(self, view, steps):
        """Words in a search field are of no use without Enter, and models often leave it to a slow second look."""
        last = steps[-1] if steps else None
        if last and last.do == "type" and last.ref and FINDING.search(self.goal):
            target = view.observation.get(last.ref)
            if target.role in {"Text field", "Dropdown"} and re.search(r"search|खोज", target.label, re.I):
                return [*steps, replace(last, do="key", ref=None, text="", key="enter", risky=False)]
        return steps

    @staticmethod
    def _leaves(view, step):
        """Words for a search go into the address bar although the page has a search field."""
        if step.do != "type" or not step.ref or re.search(r"\w\.\w", step.text) or not BROWSER.search(view.window.title):
            return False
        fields = [t for t in view.observation.targets if t.role in {"Text field", "Dropdown"} and t.enabled is not False]
        return bool(ADDRESS.search(view.observation.get(step.ref).label)) and any(
            re.search(r"search|खोज", t.label, re.I) and not ADDRESS.search(t.label) for t in fields)

    @staticmethod
    def _pointed(steps):
        """Typing goes to the cursor, so typing at a place needs a click there first."""
        for before, s in zip([None, *steps], steps):
            if s.do == "type" and s.at and not s.ref:
                if not (before and before.do == "click" and before.at == s.at):
                    yield replace(s, do="click", text="")
                s = replace(s, at=None)
            yield s

    @staticmethod
    def _shorter(view, steps):
        """Typing into a field chooses it already. A click on it first would only take the mouse and the front window."""
        field = lambda s: s.ref and (view.observation.get(s.ref).role == "Text field" or view.observation.get(s.ref).editable)
        for i in range(len(steps)-2):           # click, select all, perhaps delete, type: that is one step
            first, middle, *rest = steps[i:]
            if rest[0].do == "key" and rest[0].key in {"backspace", "delete"}:
                rest = rest[1:]
            if first.do == "click" and not first.hold and field(first) and middle.do == "key" and middle.key == "ctrl+a" \
                    and rest and rest[0].do == "type" and rest[0].ref == first.ref:
                steps = [*steps[:i], replace(rest[0], clear=True), *rest[1:]]
                break
        return [s for s, after in zip(steps, [*steps[1:], None])
                if not (s.do == "click" and after and after.do == "type" and after.ref == s.ref and field(s))]

    @staticmethod
    def _writable(view, step):
        """A search field with suggestions. For a click by place, the control there counts."""
        target = view.observation.get(step.ref) if step.ref else None
        if target is None and step.at:
            x, y = view.point(*step.at)
            target = next((t for t in view.observation.targets if t.role == "Dropdown"
                           and t.box[0] <= x <= t.box[0]+t.box[2] and t.box[1] <= y <= t.box[1]+t.box[3]), None)
        return bool(target and target.editable)

    def _silent_player(self, view, reply):
        """It says the song plays, but YouTube shows no Pause button. Said after the page had time to load."""
        if reply.status != "done" or reply.steps or not view or "YouTube" not in view.window.title \
                or not PLAY.search(self.goal) or NOT_PLAY.search(self.goal):
            return False
        return not any(t.role == "Button" and re.match(r"pause|रोकें|रुकें", t.label, re.I) for t in view.observation.targets)

    def _words(self, step, name, role):
        shown = name or step.what
        thing = {"type": step.text, "open_app": step.text, "open_url": step.text, "switch": step.text, "key": step.key,
                 "scroll": step.direction, **dict.fromkeys(FILE_STEPS, step.text), "window": step.text, "copy_text": step.text,
                 "save_task": step.text, "forget_task": step.text, **dict.fromkeys(("later", "remind", "cancel_later", "remember"), step.text), "wait": f"{step.amount} s", "set": f"{step.amount}%",
                 "system": step.text + (f" {step.amount}%" if step.text in {"volume", "brightness"} else "")}.get(step.do, "")
        where = f'"{shown[:80]}"' if shown else ""
        if step.do in OWN:
            where = f'"{step.into[:200]}"' if step.into else ""
            if step.do in {"later", "remind"} and not step.into:
                where = f"{step.amount} min"
            if step.do in FILE_STEPS and name:       # the real names, once they are known
                thing, where = name[:300], ""
        words = messages.pick(messages.STEPS[step.do], self.language)
        return " ".join(x for x in (words, f'"{thing[:200]}"' if thing else "", f"→ {where}" if thing and where else where) if x)

    def _act(self, view, steps):
        """Run the steps in order. Returns a code that ends the goal, or None to look and think again."""
        steps = [self._typable(view, self._by_label(view, s)) for s in steps]
        if any(self._mixed_up(view, s) for s in steps):
            self._note("the suggested steps", "not done: an id did not belong to the label in what")
            return None
        odd = next((s for s in steps if self._contradicts(view, s)), None)
        if odd and (re.search(r"\d", odd.what) or (odd.do, odd.what) != self._doubt):
            self._doubt = odd.do, odd.what  # said twice without a number: perhaps it only translated the label
            self._note("the suggested steps", f"not done: that id is {view.observation.get(odd.ref).label[:80]!r}, not what you named. "
                       "If yours is not in the list, scroll to it first")
            return None
        leaving = next((s for s in steps if self._leaves(view, s)), None)
        if leaving and leaving.text != self._doubt:
            self._doubt = leaving.text      # said twice, the model means it
            self._note("the suggested steps", LEAVES)
            return None
        if any(self._whole_window(view, s) for s in steps):
            self._note("the suggested steps", WHOLE)
            return None
        steps = self._searched(view, self._shorter(view, list(self._pointed(steps))))
        self._working()
        self.spent["steps"] += len(steps)
        names = [self._name(view, s) for s in steps]
        wrong = next((n for s, n in zip(steps, names) if self._elsewhere(s, *n)), None)
        if wrong and wrong != self._doubt:
            self._doubt = wrong             # said twice, the model means it
            self._note("the suggested steps", f"not done: at that x and y is {wrong[1]} {wrong[0]!r}. Use the newest picture of this window")
            return None
        lines = [self._words(s, *n) for s, n in zip(steps, names)]
        if not self.settings.allow_actions and any(s.do not in {"point", "wait", "wait_download"} for s in steps):
            self.emit("say", "\n".join(lines) + "\n" + messages.pick(messages.ENABLE, self.language))
            return "proposed"
        agreed = [None]*len(steps)          # the name the user agreed to, if this step was asked about
        touching = [s.do not in {"point", "wait", "scroll", "wait_download"} for s in steps]
        if self.settings.each_step and any(touching):
            flagged = [risk.ask(s, *n, self.words) for s, n in zip(steps, names)]
            text = "\n".join(("! " if f else "") + f"{i}. {line}" for i, (line, f) in enumerate(zip(lines, flagged), 1))
            if not self._agree(text, any(flagged)):
                return self._refused()
            agreed = [n[0] for n in names]
            self._working()
        fronted = False
        for index, step in enumerate(steps):
            if self.stop.is_set():
                return "stopped"
            if self._notes:                 # the user said something new: plan again
                self._note("the remaining steps", "dropped because the user added a note")
                return None
            inside = step.do not in OUTSIDE
            if inside and view is None:
                self._note(lines[index], "not done: no window is chosen, open or switch to one first")
                return None
            if not self.armed():
                return "no_stop"
            role = names[index][1]
            pressed = step.do == "click" and role in PRESSED_ONCE and names[index][0]
            if pressed and pressed == self._silent:
                self._clicked, self._scrolled = pressed, False
                self._note(lines[index], AGAIN)
                return None
            if pressed and index == 0 and pressed == self._clicked and pressed not in self._repeat:
                self._repeat.add(pressed)   # asked once per goal and button
                self._note(lines[index], TWICE)
                return None
            if step.do == "set" and self._moved.get(names[index][0]) is False:
                self._moved[names[index][0]] = True         # "a little less" must not become less and less
                self._note(lines[index], MOVED)
                return None
            quiet = bool(step.ref) and not step.hold and step.do in {"click", "type", "set"} \
                and pressed not in self._unsure     # may work without the mouse, even in the background
            if inside and not quiet and not fronted:
                code = self.desktop.bring(view.window, self.stop)["code"]
                if code != "done":
                    return self._failed(lines[index], code)
                fronted = True
            if inside and not quiet and step.do in {"key", "type"} and not step.ref:
                code = self._caret(view)
                if code != "done":
                    return self._failed(lines[index], code)
            if inside and not step.ref:     # now in front, and earlier steps may have moved the focus
                names[index] = self._name(view, step)
            job = None
            if step.do in FILE_STEPS:       # only now, because the steps before may have made or moved something
                try:
                    job = self.files.plan(step.do, step.text, step.into, self.words)
                except FileError as exc:
                    if step.do == "new_folder" and exc.code == "file_exists":
                        self._note(lines[index], "it is there already, use it")
                        self._worked = index + 1 == len(steps)
                        continue
                    if isinstance(exc, Several):
                        self.emit("say", messages.pick(messages.SEVERAL, self.language) + "".join(f"\n{p.name}  [{p.parent.name}]" for p in exc.paths))
                    self._note(lines[index], FILED.get(exc.code, RESULTS["error"]))
                    return None
                names[index] = job.words, ""
            name, role = names[index]
            if step.do == "window" and step.text == "close" and not step.into and view and BROWSER.search(view.window.title) and re.search(r"\btabs?\b|टैब", self.words, re.I):
                self._note(lines[index], WHOLE)
                return None
            if inside and step.do == "type" and not step.ref and role in {"Button", "Link", "Checkbox", "Radio button", "Menu item", "Tab"} \
                    and any(brain.is_page(t, view) for t in view.observation.targets):
                self._note(lines[index], NO_FIELD)
                return None
            if inside and (risk.HUMAN.search(name) or step.do == "click" and risk.HUMAN.search(step.what)):
                return self._failed(lines[index], "human")
            if risk.ask(step, name, role, self.words, job) and agreed[index] != name:
                if not self._agree(self._words(step, name, role), True):
                    return self._refused()
                self._working()
                fronted = False
                if inside and not quiet:    # answering put P-Dive in front
                    code = self.desktop.bring(view.window, self.stop)["code"]
                    if code != "done":
                        return self._failed(lines[index], code)
                    fronted = True
            before = {(w.token, w.title) for w in self.desktop.windows()}
            self.emit("step", self._words(step, name, role))
            if inside and (spot := self._spot(view, step)):
                self.emit("cursor", spot)
            if step.do == "scroll" and step.text:
                code = self._seek(view, step, lines[index])
                self._scrolled = False
                return None if code == "told" else self._failed(lines[index], code)
            code = self._own(view, step, job, lines[index]) if step.do in OWN \
                else self._do(view, step, name, quiet)
            if code == "told":              # the reason is in the history already
                return None
            if code == "needs_hand":
                code = "done" if fronted else self.desktop.bring(view.window, self.stop)["code"]
                fronted = code == "done"
                code = self._do(view, step, name) if fronted else code
                self._field = None              # a real click moved the focus here, an older field must not take it back
            elif quiet:
                self._field = (view.window.token, view.observation.get(step.ref), step.do)
            else:
                self._field = None
            if code != "done":
                return self._failed(lines[index], code)
            if step.do == "set":
                self._moved.setdefault(name, False)
            searched = step.do == "type" and index + 1 == len(steps) and risk.SEARCH.search(name)
            if step.do not in OWN:
                self._note(lines[index], f"done, it is now at {self._level}%" if step.do == "set" else NOT_SENT if searched
                           else HOLDS if step.do == "type" and self._exact else "done")
            if step.do != "scroll":
                self._absent.clear()        # the window may show something else now
            self._worked, self._scrolled = index + 1 == len(steps), step.do == "scroll"
            self._clicked = pressed or ""
            self._went = step.do == "open_url" or step.key == "enter" or step.do == "click" and role == "Link"
            if step.do in {"open_app", "open_url", "switch", "open_file", "show_file", "wait_download", "window"}:
                self._later(steps, index)
                return None
            if step.do != "wait" and self.stop.wait(self._settle*(4 if self.settings.slow else 1 if step.do in {"click", "double_click", "key"} else .2)):
                return "stopped"
            if role == "Dropdown" and step.do == "click" and index + 1 < len(steps) and not self._writable(view, step):
                self._note("the remaining steps", "not done yet: the list has just opened, click the option in it")
                return None
            if self._follow(before):
                self._later(steps, index)
                return None
        return None

    def _later(self, steps, index):
        """The window has changed, so the steps after this one were not done. Without this note a model may think they were."""
        if index + 1 < len(steps):
            self._note("the remaining steps", LEFT)

    @staticmethod
    def _spot(view, step):
        """Where on the screen a step happens, for showing it."""
        target = view.observation.get(step.ref) if step.ref else None
        return target.center if target else view.point(*step.at) if step.at else None

    def _caret(self, view):
        """A field filled without the mouse has no keyboard focus yet. Give it that before a key goes there."""
        field, self._field = self._field, None
        if field is None or field[0] != view.window.token:
            return "done"
        code = self.desktop.do(view.window, self.stop, "caret", field[1])["code"]
        return code if field[2] == "type" or code in HANDS else "done"      # a clicked button may be gone by now

    def _working(self):
        """After a question, let the small bar turn click-through first, or it could cover the place to click."""
        self.emit("state", "working")
        if self._solid:
            self._solid = False
            self.stop.wait(min(self._settle, .1))

    def _agree(self, text, sensitive):
        self.emit("state", "asking")
        self._solid = True
        begun = time.monotonic()
        try:
            return self.ask(f"{messages.pick(messages.APPROVE, self.language)}\n{text}", sensitive)
        finally:
            self.spent["asked_ms"] += (time.monotonic() - begun)*1000

    def _refused(self):
        if self.stop.is_set():
            return "stopped"
        if self._notes:                     # "no, do it this way": carry on with the correction
            self._note("the suggested steps", "the user said no and added a note")
            return None
        return "declined"

    def _failed(self, line, code):
        if code == "stopped" or self.stop.is_set():
            return "stopped"
        if code == "no_stop":
            return code
        if code not in HANDS:
            self._note(line, RESULTS.get(code, RESULTS["error"]))
            if code == "gone":
                self.window = self._front()
            return None
        # The user took over. Wait for their hands to rest, then look again.
        self.pauses += 1
        if self.pauses > MAX_PAUSES:
            return "takeover"
        self.emit("state", "paused")
        self.emit("say", messages.pick(messages.PAUSED, self.language))
        limit = self._clock() + 120
        while self._idle() < 2:
            if self.stop.wait(.1):
                return "stopped"
            if self._clock() > limit:
                return "takeover"
        if code == "not_foreground" and not self._agree(messages.pick(messages.GO_BACK, self.language) + f' "{self.window.title[:80]}"', False):
            return self._refused()
        self._note(line, "stopped halfway: the user used the mouse or keyboard, look again")
        return None

    def _follow(self, before):
        """Move to a window that the last step opened, such as a dialog. Other windows stay unread."""
        known = {token for token, _ in before}
        fresh = [w for i, w in enumerate(self.desktop.windows()) if w.token not in known
                 and (i == 0 or self.window and w.identity[1] == self.window.identity[1])]
        if fresh:
            self.window = fresh[0]
        return bool(fresh)

    def _own(self, view, step, job, line):
        """Steps P-Dive does itself, without anybody's window. It notes what the model should know. "told" means: not done, look again."""
        do, note = step.do, "done"
        try:
            if do in {"open_file", "show_file"}:
                code = self._opened(lambda: self.files.run(job, self.stop), 8, job.sources[0].stem)
                note = "done" if code == "done" else "it was opened. No new window was seen, so it may have opened behind or without one. Do not open it again: give done"
                code = "done" if code == "timeout" else code
            elif job:
                self.emit("state", "working")
                count = self.files.run(job, self.stop)
                note, code = f"done: {count}" if count > 1 else "done", "done"
            elif do == "undo_file":
                note, code = f"done: {self.files.undo()} taken back", "done"
            elif do == "wait_download":
                note, code = self._download(step.amount), "done"
            elif do == "copy_text":
                code = "done" if pc.copy_text(step.text) else "error"
            elif do == "save_task":
                code = "done" if self.tasks.save(step.text, step.into) else "error"
            elif do == "forget_task":
                code, note = ("done", "done") if self.tasks.forget(step.text) else ("error", "")
            elif do in {"later", "remind"}:
                at = self.later.add(step.text, None if step.into else step.amount, step.into, do == "remind")
                code, note = ("done", f"done: set for {self.later.when(at)}") if at else ("told", "not done: that time is not possible, or too many are set")
            elif do == "cancel_later":
                count = self.later.forget(step.text)
                code, note = ("done", f"done: {count} taken back") if count else ("told", "not done: nothing with these words is set")
            elif do == "remember":
                code = "done" if self.settings.remember(step.text) else "error"
            elif do == "window" or step.text == "show_desktop":
                code = self._arrange(view, step)
            else:
                code, note = self._computer.do(step.text, step.amount, self.stop)
                note = f"done: {note}" if code == "done" else note
        except FileError as exc:
            code, note = "stopped" if exc.code == "stopped" else "told", FILED.get(exc.code, RESULTS["error"])
        if code in {"still_open", "gone"}:
            code, note = "told", STILL_OPEN if code == "still_open" else "not done: no such window is open"
        if code in {"done", "told"}:
            self._note(line, note)
        return code

    def _called(self, name, there, inside=True):
        """The window with this name. People also name one by what it shows, so that is read too, on this PC only."""
        plain = lambda text: " ".join(TOKEN.findall(text.casefold()))
        said = [w for w in there if plain(w.title) and f" {plain(w.title)} " in f" {plain(self.words)} "
                and f" {plain(name)} " in f" {plain(w.title)} "]
        if len(said) == 1:
            return said[0]                  # the name is short, but the user said the whole title
        title = installed.find(name, {w.title for w in there})
        if title or not inside:
            return next((w for w in there if w.title == title), None)
        words, hits = set(TOKEN.findall(GENERIC.sub(" ", name).casefold())), []
        for window in there[:8] if words else ():
            if self.stop.is_set():
                return None
            try:
                shown = " ".join(t.label for t in self.desktop.look(window).observation.targets if not t.suspicious)
            except ObserveError:
                continue
            if words <= set(TOKEN.findall(shown.casefold())):
                hits.append(window)
        hits = [w for w in hits if not self.window or w.token != self.window.token] or hits     # they mean another one
        return hits[0] if len(hits) == 1 else None

    def _arrange(self, view, step):
        run = self._computer.arrange
        if step.do == "system":             # show_desktop
            for w in self.desktop.windows():
                if (code := run(w, "minimize", self.stop)) == "stopped":
                    return code
            self.window = None
            return "done"
        there = [w for w in [*self.desktop.windows(), *self._folded()] if not risk.private(w.title)]
        target = self._called(step.into, there, step.text != "close") if step.into \
            else next((w for w in there if self.window and w.token == self.window.token), None)
        if target is None:
            return "gone"
        code = run(target, step.text, self.stop)
        if code == "still_open":
            self.window = next((w for w in self.desktop.windows() if w.identity[1] == target.identity[1]), target)      # perhaps its question
        elif code == "done" and step.text in {"minimize", "close"}:
            self.window = self._front()
        elif code == "done":
            self.window = target
        return code

    def _download(self, minutes):
        """Wait for a file in Downloads. Without minutes only until it is plain that it started."""
        begun, size = self._clock(), 0
        try:
            while not self.stop.is_set():
                fresh, going = self.files.downloading(self._had)
                waited = self._clock() - begun
                if fresh and going is None:
                    return "done: the file is complete, it is Downloads/newest"
                if self._notes:
                    return "waiting ended because the user said something new"
                if getattr(self.settings, "waiting", False):
                    return "waiting ended because the user asked for something else, which comes next. If only this download is left of the goal, give done"
                size = going if going is not None else size
                if waited > (minutes*60 if minutes and going is not None else self._settle*50) or going is not None and not minutes:
                    break
                if going is not None:
                    self.emit("state", "downloading")
                self.stop.wait(max(.05, self._settle))
        finally:
            self._waited += self._clock() - begun
        if self.files.downloading(self._had)[1] is None:
            return "no download has started. The site may show another button, a question or a countdown first. Look"
        return f"it is downloading, {size//1000000} MB so far. The user is told by the program when it is complete"

    def _do(self, view, step, name, quiet=False):
        desktop, do = self.desktop, step.do
        if do == "wait":
            return "stopped" if self.stop.wait(step.amount) else "done"
        if do == "open_app":
            return self._open_app(step.text)
        if do == "open_url":
            return self._open_page(step.text)
        if do == "switch":
            there = [w for w in [*desktop.windows(), *self._folded()] if not risk.private(w.title)]
            target = self._called(step.text, there)
            if target is None:
                self._note(self._words(step, "", ""), NO_WINDOW)
                return "told"
            self.window = target
            return desktop.bring(target, self.stop)["code"]
        target = view.observation.get(step.ref) if step.ref else None
        at = target.center if target else view.point(*step.at) if step.at else None
        if do == "point":
            box = target.box if target else (at[0]-30, at[1]-30, 60, 60)
            self.emit("highlight", (box, step.what or name))
            return "done"
        if do == "key":
            if "esc" in step.key:
                self.own_esc = time.monotonic() + 1.2
            return desktop.do(view.window, self.stop, "key", key=step.key)["code"]
        if do == "scroll":
            x, y = at or self._list(view) or view.point(500, 500)
            return desktop.do(view.window, self.stop, "scroll", box=[x, y, 0, 0], direction=step.direction, amount=step.amount)["code"]
        if do == "type":
            reply = desktop.do(view.window, self.stop, "type", target, text=step.text, **({"clear": True} if step.clear else {}), **({"quiet": True} if quiet else {}))
            self._exact = (quiet or step.clear) and reply["code"] == "done" and reply.get("verified") is True
            self._read_back = quiet and self._exact
            return self._sent(reply)
        if do == "set":
            if target is None or target.role != "Slider":
                return "not_slider"
            reply = desktop.do(view.window, self.stop, "set", target, percent=step.amount, **({"quiet": True} if quiet else {}))
            self._level = reply.get("value")
            return reply["code"]
        if step.hold and do == "click":
            box = {} if target else {"box": [*at, 0, 0], "under": name}
            return desktop.do(view.window, self.stop, "invoke" if target else "point", target, hold=step.hold, **box)["code"]
        action = {"click": "invoke", "double_click": "double", "right_click": "right", "drag": "drag"}[do]
        if target:
            if target.role == "Text" and do == "click":
                if quiet:
                    return "needs_hand"     # plain text has no action of its own, but the place may
                return desktop.do(view.window, self.stop, "point", box=list(target.box))["code"]
            return desktop.do(view.window, self.stop, action, target, **({"quiet": True} if quiet else {}))["code"]
        if not desktop.unchanged(view, at):
            return "changed"
        more = {"to": list(view.point(*step.to))} if do == "drag" else {}
        return desktop.do(view.window, self.stop, "point" if do == "click" else action, box=[*at, 0, 0], under=name, **more)["code"]

    def _seek(self, view, step, line):
        """Scroll until something with this name is visible, without asking the model after every page."""
        name = re.compile(rf"(?<!\w){re.escape(' '.join(step.text.split()))}(?!\w)", re.I)
        shows = lambda v: any(name.search(t.label) for t in v.observation.targets if t.role not in {"Text field", "Dropdown"})
        found, key = shows(view), (view.window.token, view.window.title, name.pattern.casefold())
        if not found and key in self._absent:
            self._note(line, ABSENT)
            return "told"
        if not found:                       # in one go, if the program tells about what is not visible
            code = self.desktop.do(view.window, self.stop, "reveal", text=" ".join(step.text.split()), quiet=True)["code"]
            if code in HANDS or code in {"stopped", "gone", "no_stop"}:
                return code
            if code == "done":
                try:
                    view = self.desktop.look(view.window)
                except ObserveError as exc:
                    self._note(line, exc.code)
                    return "told"
                found = shows(view)
        back, begun = {"down": "up", "up": "down", "left": "right", "right": "left"}[step.direction], self._clock()
        ends = 0
        for way in (step.direction, back):
            still = 0
            for _ in range(80):
                if found or still > 1 or self._clock() - begun > 15:
                    break
                code = self._do(view, replace(step, direction=way, amount=2 if way == step.direction else 4), "")
                if code != "done":
                    return code
                if self.stop.wait(self._settle*.4):
                    return "stopped"
                last = view
                try:
                    view = self.desktop.look(view.window)
                except ObserveError as exc:
                    self._note(line, exc.code)
                    return "told"
                found, still = shows(view), still + 1 if self.desktop.same(last, view) else 0
                if self._notes:             # the user said something new
                    return "told"
            ends += still > 1
        if not found and ends == 2:
            self._absent.add(key)
        self._note(line, FOUND if found else ABSENT if ends == 2 else NOT_FOUND)
        return "told"

    @staticmethod
    def _list(view):
        """A point inside the biggest visible list. Models often forget to say where to scroll."""
        lists = [t for t in view.observation.targets if t.role == "List"]
        if lists:
            return max(lists, key=lambda t: t.box[2]*t.box[3]).center
        columns = {}
        for t in view.observation.targets:
            if t.role in {"List item", "Tree item"}:
                columns.setdefault(t.box[0], []).append(t.center)
        longest = max(columns.values(), key=len, default=())
        return sorted(longest, key=lambda at: at[1])[len(longest)//2] if len(longest) > 2 else None

    @staticmethod
    def _sent(reply):
        """Typing that stopped halfway must not be repeated blindly."""
        return "error" if reply["code"] in {"error", "timeout"} and reply["acted"] else reply["code"]

    def _open_app(self, wanted):
        found = self._resolve(wanted)
        if found is None:
            self._note(f"open {wanted[:40]}", "no such app in the Start menu, or P-Dive may not open it")
            return "unsupported"
        name, start = found
        if open_now := self._already(name):
            self.window = open_now
            return self.desktop.bring(open_now, self.stop)["code"]
        code = self._opened(start, 8, name)
        if code != "timeout":
            return code
        self._note(f"open {wanted[:40]}", SLOW_START)
        return "told"

    def _already(self, name):
        """The window of an app that is open, also minimized. A second Chrome is never what "open Chrome" means."""
        if EDITORS.search(name) or FRESH.search(self.words):
            return None
        plain = lambda text: " ".join(TOKEN.findall(text.casefold()))
        want = plain(name)
        fits = lambda w: (f" {plain(w.title)}".endswith(f" {want}") and (not BROWSER.search(w.title) or bool(BROWSER.search(name)))
                          and not risk.private(w.title))
        return next(filter(fits, self.desktop.windows()), None) or next(filter(fits, self._folded()), None)

    def _open_tab(self, name):
        """An empty tab in the Chrome that is open. Without one, Chrome itself."""
        there = self._already(name) or self._already("Google " + name)
        if there is None:
            return self._open_app(name)
        self.window = there
        code = self.desktop.bring(there, self.stop)["code"]
        return self.desktop.do(there, self.stop, "key", key="ctrl+t")["code"] if code == "done" else code

    def _folded(self):
        return getattr(self.desktop, "minimized", list)()

    def _to_tab(self, window, wanted):
        """Go to a tab that is already open in this browser window. Its name stays on this PC."""
        if risk.private(window.title):
            return False
        try:
            view = self.desktop.look(window)
        except ObserveError:
            return False
        tab = next((t for t in view.observation.targets if t.role == "Tab" and wanted(t.label)), None)
        return tab is not None and self.desktop.do(window, self.stop, "invoke", tab, quiet=True)["code"] == "done"

    def _open_page(self, url):
        """In the browser window that is already open. A site that is already showing there is not opened a second time."""
        browsers = lambda: {w.token: w for w in self.desktop.windows() if BROWSER.search(w.title)}
        old, parts = browsers(), urlsplit(url)
        site = (installed.host(url) or "").split(".")
        if parts.path in {"", "/"} and not parts.query and len(site) == 2:
            here = lambda text: re.search(rf"\b{re.escape(site[0])}\b", BROWSER.sub("", text), re.I) and not risk.private(text)
            folded = [w for w in self._folded() if BROWSER.search(w.title)] if not any(here(w.title) for w in old.values()) else []
            for w in folded[:1]:            # minimized by the user: unfold it and look for the site in there
                if self.desktop.bring(w, self.stop)["code"] == "done":
                    old[w.token] = w
            for w in sorted(old.values(), key=lambda w: not here(w.title))[:3]:
                if here(w.title) or self._to_tab(w, here):
                    self.window = w
                    return self.desktop.bring(w, self.stop)["code"]
        if not any(CHROME.search(w.title) for w in old.values()):       # a minimized Chrome gets the tab, instead of a new window
            for w in [w for w in self._folded() if CHROME.search(w.title) and not risk.private(w.title)][:1]:
                if self.desktop.bring(w, self.stop)["code"] == "done":
                    old[w.token] = w
        code = self._opened(lambda: self._browse(url), 3 if old else 8)
        if code != "timeout":
            return code
        # The tab may have opened in a browser window that stayed behind.
        changed = next((w for t, w in browsers().items() if t not in old or old[t].title != w.title), None)
        if changed is None:
            return code
        self.window = changed
        return self.desktop.bring(changed, self.stop)["code"]

    def _opened(self, start, seconds, name=""):
        there = self.desktop.windows()
        before, known = next(((w.token, w.title) for w in there), None), {w.token for w in there}
        try:
            start()
        except OSError:
            return "error"
        begun = self._clock()
        limit = begun + seconds
        while self._clock() < limit:
            if self.stop.wait(.2):
                return "stopped"
            # Only what came to the front. A title changing in the background is not this app.
            there = self.desktop.windows()
            front = next(iter(there), None)
            if front and (front.token, front.title) != before:
                self.stop.wait(.6)          # let it draw
                self.window = front
                return "done"
            behind = next((w for w in there if w.token not in known), None) if name and self._clock() - begun > 1 else None
            if behind:                      # Windows may refuse to put a new window in front
                self.window = behind
                return self.desktop.bring(behind, self.stop)["code"]
        # It may have been open already.
        title = installed.find(name, {w.title for w in self.desktop.windows()}) if name else None
        already = next((w for w in self.desktop.windows() if w.title == title), None)
        if already:
            self.window = already
            return self.desktop.bring(already, self.stop)["code"]
        return "timeout"
