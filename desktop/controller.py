"""Connects the user interface to the planner and agent. No Tk here, so tests can drive it."""
from collections import deque
import threading
import time
from typing import NamedTuple

from core import messages
from core.contracts import Intent, Observation, RequestError, Risk
from core.plan import RISKS, describe, items, render
from engines import apps, browser, diagnostics, native
from engines.files import Sandbox
from engines.input import ObserveError
from engines.interruption import StopSignal
from engines.orchestrator import DryRun
from engines.orchestrator.agent import Agent
from engines.orchestrator.executor import Executor
from engines.orchestrator.pilot import Pilot
from engines.planner import MAX_GOAL, ON_SCREEN, interpret
from engines.planner.language import changes, for_computer, plain_answer, refuses
from engines.voice.languages import codes, short

# Handled on this PC even when the AI is on: they need no reasoning, or must not be interpreted.
LOCAL = {Intent.DIAGNOSE_MIC, Intent.UNMUTE_MIC, Intent.FOLLOW_SCREEN}
ALONE = 300                                 # seconds to wait for a yes when the clock started the work
AUDITED = {"done", "unverified", "partial", "declined", "stopped", "question"}


class Order(NamedTuple):
    text: str
    language: str
    timed: bool                             # given by the clock, perhaps with nobody there
    said: float | None                      # when, if that is known and not just now


class Controller:
    """emit(kind, value) must be thread-safe. One job runs at a time. With the AI a new order waits for the running goal, and without it
    replaces it."""

    def __init__(self, desktop, stop, voice, armed, emit, *, sandbox=None, launch=apps.launch, browse=browser.open_page,
                 privacy=diagnostics.privacy, log=lambda code, ms, spent=None: None, pilot=Pilot, tasks=None, later=None):
        self.desktop, self.stop, self.voice, self.emit, self._log = desktop, stop, voice, emit, log
        self.allow_actions = self.speak_replies = False
        self.brain = None                   # a provider with decide(), set only after the user agreed
        self.each_step = True               # ask before every group of steps, or only before risky ones
        self.pictures = self.cloud_voice = False    # each needs its own consent
        self.language, self.hints = "en", codes()   # of the last goal, and what the user speaks
        self.slow, self.wishes = False, ""  # a calmer pace, and standing wishes sent with every goal
        self.live = None                    # an open session that sees and hears, see engines/voice/live.py
        self.screen = None                  # starts the screen video for it
        self.called = ""                    # the name of the pet
        self._asking = self._sensitive = self._listening = False
        self._flight = None                 # the job that carries out goals with the AI
        self._orders, self._words = deque(maxlen=9), {}     # what comes after the running goal, and words that were given to it
        self._asked_at, self._question = 0.0, ""
        self.selected = None                # a Window, or None to use the front one
        self._typed = False                 # did the user write anything yet
        self._window = None
        self._lock = threading.Lock()
        self._job = 0
        self._worker = None
        self._answered = threading.Event()
        self._answer = False
        self.session = DryRun(self._observe)
        self._agent = Agent(self.session, Executor(
            desktop, stop, armed, window=lambda: self._window, show=lambda box: emit("highlight", box),
            sandbox=sandbox or Sandbox(), launch=launch, browse=browse, privacy=privacy), self._approve, stop)
        self.pilot = pilot(desktop, stop, armed, self._ask, emit, self, tasks=tasks, later=later)
        self.keep_wishes = lambda text: True         # writes the standing wishes to storage
        self._alone, self._due = False, None        # was this goal started by the clock, perhaps with nobody there
        self._fetching = False              # is a download being watched

    def _say(self, texts):
        return messages.pick(texts, self.language)

    @property
    def piloting(self):
        """Is a goal with the AI running, or about to? No longer from the moment of a Stop."""
        return self._flight is not None and self._flight == self._job

    @piloting.setter
    def piloting(self, on):
        self._flight = self._job if on else None

    @property
    def asking(self):
        """Does a running goal wait for a yes or no?"""
        return self.piloting and self._asking

    @property
    def waiting(self):
        """Is there an order after the running goal?"""
        return bool(self._orders)

    def remember(self, text):
        """Add one line to the standing wishes. The user sees and changes them under Instructions."""
        wishes = f"{self.wishes}\n{' '.join(text.split())}".strip()
        if len(wishes) > 1000 or not self.keep_wishes(wishes):
            return False
        self.wishes = wishes
        return True

    # Called from the interface thread

    def tick(self, ready=False):
        """Look whether the time of something has come. Work waits until a running goal has ended. ready: the AI may be started for it."""
        if self.piloting:
            return
        for row, missed in self.pilot.later.due():
            if missed or row["remind"] or not (self.brain or ready):
                self.emit("remind", ("" if row["remind"] and not missed else self._say(messages.MISSED if missed else messages.NEEDS_AI)) + row["text"])
            else:
                self._due = row["text"]
                self.emit("timed", row["text"])

    def answers(self, text):
        """Is this a bare yes or no to the question that is open now?"""
        return self.asking and plain_answer(text, self._question) is not None

    def submit(self, text, spoken=False, more=False):
        """more: the live session took these words for a detail of the running goal."""
        self._typed = self._typed or not spoken     # who types needs no hint about the microphone
        if self.answers(text):
            self._spoken_answer(plain_answer(text, self._question), text) if spoken else self.answer(plain_answer(text, self._question))
            return
        timed, self._due = text == self._due, None
        goal = interpret(text)
        self.language = goal.language
        if goal.intent is Intent.CANCEL:
            self.halt_goal_only() if self.live else self.halt()     # "ruko" ends the work, not the listening
            self.emit("say", messages.result("stopped", goal.language))
            return
        if self.brain and goal.intent not in LOCAL and 0 < len(text.strip()) <= MAX_GOAL:
            began = getattr(self.live, "began", None) if spoken else None
            order = Order(text.strip(), goal.language, timed, began or time.monotonic())
            if not self._join(order, spoken, more):
                self._start(lambda job: self._fly(order._replace(said=began), job), flies=True)
            return
        self._alone = timed

        def work():
            # Only goals about something on screen need to read a window.
            self._window = None
            if goal.intent in ON_SCREEN:
                self._window = self.selected or next(iter(self.desktop.windows()), None)
                if self._window is None:
                    raise ObserveError("no_window")
                self.emit("window", self._window.title)
            self._plan(lambda: self.session.submit(text))
        self._start(work)

    def _join(self, order, spoken, more):
        """While a goal runs: words that change it go to it, and a request of its own comes after it. False if none runs."""
        text, asked = order.text, self._question if self.asking else None
        if asked and plain_answer("haan " + text, asked):       # "Next dabao" when it asked about Next
            self.emit("say", self._say(messages.PRESS)) if self._sensitive else self.answer(True)      # for "bhej do" only a clear yes counts
            return True
        own = order.timed or self.pilot.whole(text) or not more and not changes(text) and (spoken or for_computer(text))
        with self._lock:                    # the worker looks for the next order under the same lock
            if not self.piloting:
                return False
            if not own:
                self.pilot.steer(text)
                if not spoken or for_computer(text):
                    self._words[text] = order
            elif not asked or text not in [o.text for o in self._orders]:
                self._orders.append(order)
        if own:
            self.emit("say", self._say(messages.NEXT) + text)
        # A request instead of a yes means no. But one that comes this soon was said before the question was read.
        if asked and not (own and order.said - self._asked_at < 1):
            self.answer(False)
        return True

    def choose(self, number):
        self._start(lambda: self._plan(lambda: self.session.choose(number)))

    def listen(self):
        if self.brain and self.cloud_voice:
            if self._listening:             # pressing Mic again ends the recording
                self.voice.stop.set()
                return
            self._listening = True
            threading.Thread(target=self._record, name="pdive-record", daemon=True).start()
        else:
            self._start(self._listen)

    def talk(self, on, live=None):
        """Open or close the session that sees and hears. Each has its own stop, so an old one can never be revived."""
        if self.live:
            self.live.close()
            self.live = None
        if on:
            if live is None and callable(getattr(self.brain, "live", None)):
                from engines.voice.live import Live as live
            elif live is None:              # a service without one open session: sentence by sentence
                from engines.voice.turns import Turns as live
            mine, own = [], live is not None and getattr(live, "BY_NAME", False)

            def only(run, otherwise=None):
                return lambda *value: run(*value) if self.live in mine else otherwise
            told = lambda text: lambda: self.emit("say", self._say(text))
            mine.append(live(self.brain, StopSignal(), {
                "quiet_mic": only(lambda: self._typed or told(messages.QUIET_MIC)()), "limited": only(told(messages.LIMITED)),
                "ready": only(lambda: self.emit("live_ready", None)),
                "start": only(lambda text: self.emit("spoken", text)), "note": only(lambda text: self.emit("added", text)),
                "answer": only(self._spoken_answer, "closed"), "stop": only(self.halt_goal),
                "heard": only(lambda text: self.emit("heard_live", text)), "said": only(lambda text: self.emit("said_live", text)),
                "hearing": only(self._hearing), "partial": only(lambda text: self.emit("partial", text)), "level": only(lambda level: self.emit("level", level)),
                "ended": lambda code: self._live_ended(mine[0], code)}, self.voice.mic,
                known=lambda: (*self.pilot.tasks.all, *([self.called] if own and self.called else [])), screen=self.screen, speak=lambda: self.speak_replies, working=lambda: self.piloting,
                asking=lambda: self._question if self._asking else None, hints=self.hints, alone=lambda text: self.pilot.whole(text),
                waiting=lambda: self.waiting))
            self.live = mine[0]
            self.live.start()

    def _hearing(self, name):
        """Says which microphone was chosen, and if Windows has it turned nearly down."""
        self.emit("hearing", name)

        def look():
            try:
                devices = native.run("audio")["devices"]
            except Exception:               # only a hint
                return
            level = next((d["level"] for d in devices if d["state"] == 1 and d["name"].startswith(name[:28])), 100)
            if 0 <= level < 25:
                self.emit("faint", (name, level))
        threading.Thread(target=look, name="pdive-mic-level", daemon=True).start()

    def find_mic(self):
        self._start(self._find_mic)

    def answer(self, approved):
        self._answer = approved is True
        self._answered.set()

    def halt(self):
        """Stop everything now, a voice conversation included. Also called from the hotkey thread."""
        self.pilot.forget_question()
        self.voice.stop.set()
        if live := self.live:               # may run in the hotkey thread
            live.close()
        self.halt_goal()

    def halt_goal(self):
        self.stop.set()
        with self._lock:
            self._job += 1
            self._forget_orders()
        self.session.cancel()
        self.answer(False)
        self.emit("highlight", None)

    def join(self, timeout=None):
        if self._worker:
            self._worker.join(timeout)

    def _forget_orders(self):
        self._orders.clear()
        self._words.clear()
        self.pilot.late()

    # Worker thread

    def _start(self, work, flies=False):
        previous = self._worker
        if previous and previous.is_alive():
            self.halt_goal()
        with self._lock:
            self._job += 1
            job = self._job
            self._flight = job if flies else None

        def body():
            if previous:
                previous.join()
            with self._lock:
                if job != self._job:        # stopped or replaced while waiting
                    return
                self.stop.clear()
            self.emit("busy", True)
            try:
                work(job) if flies else work()
            except ObserveError as exc:
                self.emit("say", messages.result(exc.code, self.language))
            except Exception:
                self.emit("say", messages.result("error", self.language))
            finally:
                with self._lock:
                    if self._flight == job:     # it broke off. New orders must not wait for it
                        self._flight = None
                self.emit("busy", False)
        self._worker = threading.Thread(target=body, name="pdive-worker", daemon=True)
        self._worker.start()

    def _observe(self):
        if self._window is None:
            return Observation("none", time.monotonic(), (0, 0, 1, 1), ())
        return self.desktop.observe(self._window)

    def _listen(self):
        view = self.session.observation
        self.emit("say", self._say(messages.MIC_ON))
        code, text, confidence, peak = self.voice.listen([t.label for t in view.targets] if view else ())
        if code == "heard":
            self.emit("heard", text)        # the user reads it and presses Send
            self.emit("say", f"Heard ({confidence:.0%}): {text}\nMic level: {peak:.1%}")
        else:
            level = f"\nMic level: {peak:.1%}" if code in {"mic_silent", "nothing_heard"} else ""
            self.emit("say", messages.result(code, self.language) + level)
            if code == "mic_silent":
                self.emit("suggest", self._say(messages.SUGGESTIONS["sound_settings"]))

    def _fly(self, order, job):
        """This goal with the AI, and then what the user asked for while it ran."""
        while order:
            started, self._alone = time.monotonic(), order.timed
            try:
                code, say = self.pilot.run(self.live or self.brain, order.text, order.language, self.selected, order.said)
            except Exception as exc:        # what waits must not be lost with it
                code = exc.code if isinstance(exc, ObserveError) else "error"
                say = messages.result(code, order.language)
                self.emit("say", say)
            language, order = order.language, self._next(job)
            self.emit("finished", code)
            if not order:
                self.emit("state", "idle")
            self._log(code if code in AUDITED | {"ok"} | set(messages.GEMINI) else "failed", (time.monotonic() - started)*1000, self.pilot.spent)
            self._watch_download(language)
            live = self.live
            if live:
                live.report(say)
            elif self.speak_replies and not order and not self.stop.is_set():
                self.voice.speak(say, language)

    def _next(self, job):
        """Words that came too late for the goal, then the orders that wait. With None the flight is over in the same moment, so that
        nothing said meanwhile is lost."""
        with self._lock:
            if self._job != job:
                return None
            if self.stop.is_set():
                self._forget_orders()
            late = [self._words[text] for text in self.pilot.late() if text in self._words]
            self._words.clear()
            if late:
                return late[0]._replace(text="\n".join(o.text for o in late), said=None)
            if self._orders:
                return self._orders.popleft()
            self._flight = None
            return None

    def _watch_download(self, language):
        """A film takes longer than a goal should. Tell the user when it is there, while other work goes on."""
        files = self.pilot.files
        if self._fetching or (before := self.pilot.started_downloads()) is None:
            return
        self._fetching = True

        def watch():
            still, last, told = 0, None, set()
            try:
                while still < 900:          # half an hour without a single new byte: given up or paused
                    time.sleep(self.WATCH)
                    fresh, going = files.downloading(before)
                    new = [p for p in fresh if p not in told]
                    if new:                 # told at once: another half file may lie there for ever
                        told.update(new)
                        self.emit("say", f"{messages.pick(messages.DOWNLOADED, language)}: {', '.join(p.name for p in new[:3])}")
                    if going is None:
                        if not told:
                            self.emit("say", messages.pick(messages.DOWNLOAD_STOPPED, language))
                        return
                    still, last = (still + 1 if going == last else 0), going
            finally:
                self._fetching = False
        threading.Thread(target=watch, name="pdive-download", daemon=True).start()

    WATCH = 2.0                             # seconds between two looks at Downloads

    def _plan(self, action):
        self.emit("highlight", None)
        self._handle(action())

    def _handle(self, decision):
        while True:
            view = self.session.observation
            steps = decision.plan.steps if decision.plan else ()
            act = bool(steps) and (self.allow_actions or all(s.risk is Risk.READ for s in steps))
            self.emit("say", render(decision, view, dry=bool(steps) and not act, brief=True))
            if decision.options and view:
                self.emit("options", [describe(view.get(ref)) for ref in decision.options])
            if not act:
                if steps:
                    self.emit("say", messages.pick(messages.ENABLE, decision.language))
                return
            started = time.monotonic()
            report = self._agent.run(decision)
            self._log(report.code if report.code in AUDITED else "failed", (time.monotonic() - started)*1000)
            if report.question is None:
                self._finish(decision.plan.goal, report)
                return
            decision = report.question      # bounded: the session stops re-planning after two changes

    def _finish(self, goal, report):
        language = goal.language
        if report.code != "done":
            self.emit("highlight", None)
        clicked = goal.intent is Intent.ACTIVATE and report.code == "done"
        texts, extra = messages.RESULTS.get("responded" if clicked else report.code, messages.RESULTS["error"]), ""
        if goal.intent is Intent.DIAGNOSE_MIC and report.code == "done":
            finding, suggestion, name = diagnostics.conclude(report.facts["devices"], report.facts["allowed"])
            texts = messages.FINDINGS[finding]
            if name:
                extra = f'\n{messages.pick(messages.DEFAULT_MIC, language)}: "{name}"'
            self.emit("suggest", messages.pick(messages.SUGGESTIONS[suggestion], language))
        self.emit("say", messages.pick(texts, language) + extra)
        if self.speak_replies and not self.stop.is_set():
            code = self.voice.speak(messages.pick(texts, language), language)
            if code == "no_voice" and language == "hi" and not self.stop.is_set():
                self.voice.speak(messages.pick(texts, "hinglish"), "hinglish")

    def _approve(self, step, view):
        language = self.session.decision.language if self.session.decision else self.language
        lines = [f"{messages.pick(messages.APPROVE, language)} {step.explanation}", *items(step, view)]
        if step.risk is Risk.SENSITIVE:
            lines.append("! " + messages.pick(RISKS[step.risk], language))
        return self._ask("\n  ".join(lines), step.risk is Risk.SENSITIVE)

    def _ask(self, text, sensitive):
        """Block until the user answers. Stop answers no."""
        self._answered.clear()
        if self.stop.is_set():
            return False
        self._sensitive, self._answer, self._asked_at, self._question = sensitive, False, time.monotonic(), text
        self._asking = True
        self.emit("ask", (text, sensitive))
        live = self.live
        if live:
            # The text of a risky step can hold names of files, so the session is not told them.
            live.report("The user has been asked to allow a risky step. Pass their yes or no to answer." if sensitive else "Question for the user, yes or no: " + text)
        if not self._answered.wait(ALONE if self._alone else None):
            self.emit("say", self._say(messages.UNANSWERED))
        self._asking = False
        self.emit("ask", None)
        return self._answer

    def _spoken_answer(self, yes, words="", began=None):
        """A spoken yes counts, as a click does. For a risky step the user's own words must be a bare yes, said after the question
        was shown: what the model makes of a longer sentence, or of the talk before, is not enough."""
        if not self._asking:
            return "ignored: no question is open"
        bare = plain_answer(words, self._question)
        if not yes and bare is None and refuses(words) and for_computer(words):     # "nahi, Draft dabao" says more than no
            self.emit("added", words)
            return "passed on"
        if began is not None and began - self._asked_at < .5:
            return "ignored: that was said before this question"
        if not yes and not refuses(words):      # talk in the room, or a yes that was not understood. Nothing happens while it waits
            self.emit("say", self._say(messages.PRESS))
            return "not accepted: the user's words hold no clear no. They have been asked to say only yes or no"
        if yes and self._sensitive and bare is not True:
            self.emit("say", self._say(messages.PRESS))
            return "not accepted: no clear yes was heard. The user has been asked to say only yes"
        self.answer(yes)
        return "passed on"

    def halt_goal_only(self):
        """Stop the work but keep listening."""
        self.pilot.forget_question()
        self.halt_goal()

    def _live_ended(self, which, code):
        if self.live not in {None, which}:      # another one is already open
            return
        self.live = None
        self.emit("live_ended", code)

    def _record(self):
        try:
            self.emit("say", self._say(messages.MIC_ON))
            self.emit("listening", True)
            code, pcm, peak = self.voice.record()
            self.emit("listening", False)
            if code == "heard":
                try:
                    text = self.brain.transcribe(pcm, short(self.hints))
                except RequestError as exc:
                    self.emit("say", self._say(messages.GEMINI.get(exc.code, messages.GEMINI["provider"])))
                    return
                if text:
                    self.emit("spoken", text)
                    return
                code = "nothing_heard"
            if code != "stopped":
                self.emit("say", messages.result(code, self.language) + f"\nMic level: {peak:.1%}")
        except Exception:
            self.emit("say", messages.result("error", self.language))
        finally:
            self._listening = False
            self.emit("listening", False)

    def _find_mic(self):
        """Listen on all microphones while the user talks, and pick the one that hears them best."""
        self.emit("say", self._say(messages.MIC_TEST))
        peaks = self.voice.levels()
        ranked = sorted(peaks.items(), key=lambda item: -item[1])
        lines = "\n".join(f"  {name}: {peak:.1%}" for name, peak in ranked)
        if ranked and ranked[0][1] >= .01:
            self.voice.mic = ranked[0][0]
            self.emit("mic", ranked[0][0])
            self.emit("say", f"{lines}\n{self._say(messages.MIC_CHOSEN)}{ranked[0][0]}")
        else:
            self.emit("say", f"{lines}\n{self._say(messages.MIC_DEAD)}")
