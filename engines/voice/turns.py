"""Always listening with a service that has no open voice session: each sentence is cut out here, and only that is sent.

Sound without speech never leaves this PC. The form is the same as Live, so the controller does not care which one runs."""
from collections import deque
import queue
import threading
import time

from core.contracts import RequestError
from engines.planner.language import for_computer, new_request, plain_answer, refuses, says_stop
from engines.voice.languages import short
from engines.voice.live import QUIET_LIMIT, Helper, Voice, _peak

PAUSE, LEAST, LONGEST = .8, .25, 30         # seconds of silence that end a sentence, of voice that make one, and at most
# What speech models write for noise.
NOISE = {"", "you", "thank you", "thanks for watching", "bye", "music", "[music]", "धन्यवाद", "शुक्रिया"}
MEANT = """Somebody said this near a PC that carries out spoken orders and answers questions about its screen:
"{}"
Is it an order or a question for the PC, in whatever language? Talk with other people, songs and videos are not.
Reply with one word, YES or NO."""


def sentences(chunks, pause=PAUSE):
    """Cut 16 kHz, 16-bit sound into sentences. Yields (state, value): ("level", peak) for each piece, ("said", pcm) at the end of one."""
    before, ear, said = deque(maxlen=4), Voice(), []
    voice = quiet = 0.0
    for chunk in chunks:
        long, loud = len(chunk)/32000, ear(chunk)
        yield "level", _peak(chunk)
        if not said and not loud:
            before.append(chunk)
            continue
        if not said:
            said, voice, quiet = [*before], 0.0, 0.0        # the first letter is often soft
            before.clear()
        said.append(chunk)
        voice, quiet = voice + long*loud, 0.0 if loud else quiet + long
        if quiet >= pause or sum(map(len, said)) > LONGEST*32000:
            if voice >= LEAST:
                yield "said", b"".join(said)
            said = []


class Turns:
    """hooks: start(text), answer(yes, words, began), stop(), partial(text), level(value), hearing(name), quiet_mic(), limited(), ready(), ended(code)."""
    BY_NAME = True                          # words that hold the pet's name are meant for P-Dive

    def __init__(self, provider, stop, hooks, mic="", helper=Helper, clock=time.monotonic, working=lambda: False, known=lambda: (),
                 asking=lambda: None, hints=(), **_):
        self._provider, self._stop, self._hooks, self._mic, self._helper, self._clock = provider, stop, hooks, mic, helper, clock
        self._working, self._known, self._asking, self._hints = working, known, asking, short(hints)
        self._said, self._code, self._heard_at = queue.Queue(), None, clock()
        self.began = None                   # when the user began to say what was passed on last
        self._thread = threading.Thread(target=self._main, name="pdive-turns", daemon=True)

    def start(self):
        self._stop.clear()
        self._thread.start()

    def close(self):
        self._stop.set()

    def report(self, text):
        """Nothing to tell: this service remembers no conversation."""

    def decide(self, rules, request, schema, picture=None):
        return self._provider.decide(rules, request, schema, picture)

    def _sound(self, row):
        for name in ("hearing", "level"):
            if name in row and name in self._hooks:
                self._hooks[name](row[name])

    def _end(self, code):
        self._code = self._code or code
        self._stop.set()

    def _main(self):
        try:
            helper = self._helper(self._stop, self._mic)
        except Exception:
            self._hooks["ended"]("no_mic")
            return
        helper.told = self._sound
        writer = threading.Thread(target=self._write, name="pdive-words", daemon=True)
        writer.start()
        loudest, began, told, self._heard_at = 0.0, self._clock(), False, self._clock()
        try:
            self._hooks["ready"]()
            for kind, value in sentences(helper.chunks()):
                if self._stop.is_set():
                    break
                if kind == "said":
                    self._said.put((value, self._clock() - len(value)/32000))
                    continue
                loudest = max(loudest, value)
                if not told and loudest < .003 and self._clock() - began > 40:
                    told = True
                    self._hooks["quiet_mic"]()
                if self._working():
                    self._heard_at = self._clock()
                elif self._clock() - self._heard_at > QUIET_LIMIT:
                    self._end("quiet")
        except RequestError as exc:
            self._end(exc.code)
        except Exception:
            self._end("no_mic")
        finally:
            self._said.put(None)
            helper.close()
            self._hooks["ended"](self._code or ("stopped" if self._stop.is_set() else "ended"))

    def _write(self):
        """Sound to words, one sentence after the other."""
        failed = 0
        while (row := self._said.get()) is not None and not self._stop.is_set():
            pcm, began = row
            try:
                text = self._provider.transcribe(pcm, self._hints)
                failed = 0
            except RequestError as exc:
                failed += 1
                if exc.code in {"auth", "missing_key", "no_ears"} or failed > 4:
                    self._end(exc.code)
                    return
                if exc.code == "quota":
                    self._hooks["limited"]()
                continue
            if self._stop.is_set() or text.strip(" .!।。").casefold() in NOISE:
                continue
            self._heard_at = self._clock()
            if "partial" in self._hooks:
                self._hooks["partial"](text[-300:])
            question = self._asking()
            yes = plain_answer(text, question or "")
            if says_stop(text):
                self._hooks["stop"]()
            elif question is not None and (yes is not None or refuses(text)):       # counts only if it was said after the question
                self._hooks["answer"](yes, text, began)
            elif question is not None and not new_request(text, question):          # talk in the room is no answer
                continue
            elif self._meant(text) and not self._stop.is_set():
                self.began = began
                self._hooks["start"](text)

    def _meant(self, text):
        """Is it for P-Dive? The plain cases are clear without asking."""
        if for_computer(text) or any(name.casefold() in text.casefold() for name in self._known()):
            return True
        try:
            return self._provider.generate(MEANT.format(text.replace('"', "'")[:500])).strip().upper().startswith("YES")
        except RequestError:
            return False
