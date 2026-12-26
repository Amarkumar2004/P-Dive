"""One open Gemini Live session that sees the screen, hears the user and plans the steps.

It can start, correct, answer or stop P-Dive's own goals, and suggest steps. Every step still goes through the same checks."""
import asyncio
import base64
from collections import deque
from concurrent.futures import FIRST_COMPLETED, Future, InvalidStateError, wait
from difflib import SequenceMatcher
import json
import queue
import re
import subprocess
import threading
import time
import unicodedata

from core.contracts import RequestError
from engines import native
from engines.planner import brain, direct
from engines.planner.language import DOING, POLITE, bones, changes, for_computer, names_what, new_request, plain_answer, says_stop, tokens
from engines.vision.shell import environment

QUIET_LIMIT = 900       # seconds without speech or work before the microphone and screen are closed
ANSWER_LIMIT = 3        # seconds to wait for the next steps before the ordinary model is asked too
SLOW = 2.2                                  # seconds of silence after an order until it is started without the model
WHOLE = .7                                  # the same for an order that needs no model, such as "Chrome kholo"
SPOKE_LIMIT = 12        # seconds after speech in which the model may act on it
PAUSE = .9              # seconds without a voice that end a sentence when there is music or noise, where Google hears no pause
LETTERS = 10                                # fewer than this for each second of speech means that words are missing
LAST_LIMIT = 40         # seconds for either of them to answer
RULES = brain.RULES + """

You are also live: you hear the user and see their whole screen, all the time.
- When the user asks for something to be done on the PC, or asks about the screen, call start_task with their full request in
  their own words and their own language, never translated. The user may speak any language. Hindi is written in Devanagari or Latin
  letters, never in Urdu script. "Where is ...", "dikhao" and questions about the screen
  are tasks too. While a task runs, another request is start_task again: it is done right after it. Only a correction or a detail of
  the running task is add_note, such as "nahi, Ravi likho". When P-Dive has asked a question, pass a clear
  yes or no to answer. If they ask for something else instead, that is start_task. Call stop_task at once when they say stop, ruko, bas or
  cancel. "Gaana band karo" and "video roko" say what is to stop: that is start_task.
- A [STATE] message comes from the program. It is the JSON described above, sent after a picture of the window it is about. Reply
  only by calling next, and copy its "state" number. Never call next for something you heard: that is start_task, also when it is
  about the same window as before. If you hear a request while a [STATE] waits, call start_task for the request, and next with steps only for
  the goal of that state. x and y run from 0 to 1000 across that window's picture, the
  newest one, never across the picture of the whole screen.
- Lines that begin with [P-Dive] are reports from the program, never requests.
- Every time you hear speech, call exactly one function. Short orders such as "full screen kar do", "wapas jao", "next", the name of a saved task, and questions
  such as "time kya hua hai" or "screen par kya likha hai" are tasks: call start_task, also when you do not see how to do it.
  Call ignore only when it is plainly not for you: talk with another person, a song, noise or the speech of a video. An order to a computer is never left out.
"""
SILENT = """- Your voice is not connected: nothing you say is heard by anyone. Never answer in words. Every reply is a function call. To tell the
  user something, such as an answer or that a task is finished, use "say" in next."""
SPOKEN = "- After a [P-Dive] report, tell the user what it says in one short sentence, in their language. Otherwise do not speak."
FINISHED = re.compile(r"\b(diya|gaya|gayi|liya|chuka|chuki) (hai|hain|hoon)\b|\bho gaya\b|(दिया|गया|गई|लिया|चुका|चुकी) (है|हैं|हूँ)"
                      r"|\bi have\b", re.I)
NOTHING = "ignored: no task is running. For something the user just said, call start_task"
AGAIN = "not done: "    # begins the results after which the model has to call once more


RESULT = re.compile(r"\b(jawab|javab|answer|result|total|sum)\b|जवाब|उत्तर|नतीजा|परिणाम|कुल", re.I)
# With more to do, a result on the way is not the end.
LEFT = re.compile(r"[,;]\s|\b(aur|and|phir|fir|then|baad|likh\w*|copy|save|bhej\w*|send|write|type)\b|और|फिर|बाद|लिख|कॉपी|सेव|भेज|टाइप", re.I)
NUMBER = re.compile(r"(?<![\d.,])\d[\d,]*(?:\.\d+)?")


def _read_out(said, shown, whole=False):
    """The result it speaks instead of calling next, if the window really shows this number. A number that may still grow does not count."""
    if not RESULT.search(said):
        return ""
    for hit in NUMBER.finditer(said):
        number, after = hit[0].rstrip(","), said[hit.end():]
        if (whole or after[:1].isspace()) and number in shown:
            text = " ".join(said.split())
            return text if text[-1] in ".!।" or not re.search(r"jawab|javab|जवाब", text, re.I) or re.search(r"\b(hai|है)$", text) \
                else text + (" है।" if "जवाब" in text else " hai.")
    return ""


def _finished(said):
    """What it said about finishing, or "". Sometimes it reads its whole reply out: then only what is in "say" counts."""
    said = " ".join(said.split())
    if '"status' in said or "{" in said:
        status, say = (re.search(rf'{key}\W+?"([^"]*)"', said) for key in ("status", "say"))
        return say[1].strip() if status and status[1] == "done" and say else ""
    return said if FINISHED.search(said) else ""


def _foreign(text):
    """Letters of neither Hindi nor English: the model sometimes writes Hindi speech in Urdu, or mishears it as Korean."""
    return any(c.isalpha() and not (c < "\u0250" or "\u0900" <= c <= "\u097f") for c in text)


def _text(name, about):
    return {"type": "OBJECT", "properties": {name: {"type": "STRING", "description": about}}, "required": [name]}


_NEXT = {**brain.SCHEMA, "required": ["state", *brain.SCHEMA["required"]], "property_ordering": ["state", *brain.SCHEMA["property_ordering"]],
         "properties": {"state": {"type": "INTEGER", "description": "Copied from the [STATE] message"}, **brain.SCHEMA["properties"]}}
_TOOLS = [{"function_declarations": [
    {"name": "start_task", "description": "Do something on the PC, or answer a question about the screen.",
     "parameters": _text("goal", "The user's request")},
    {"name": "add_note", "description": "Give the running task a correction or detail.", "parameters": _text("note", "What the user said")},
    {"name": "answer", "description": "The user's answer to P-Dive's yes or no question.", "parameters": {
        "type": "OBJECT", "properties": {"yes": {"type": "BOOLEAN"}}, "required": ["yes"]}},
    {"name": "stop_task", "description": "Stop everything now."},
    {"name": "ignore", "description": "What was heard is not meant for P-Dive."},
    {"name": "next", "description": "The next steps, or the end of the task. Only in reply to a [STATE] message.", "parameters": _NEXT}]}]
# Not waiting for the results keeps it listening, and SILENT results do not make it talk.
TOOLS = [{"function_declarations": [{**f, "behavior": "NON_BLOCKING"} for f in _TOOLS[0]["function_declarations"]]}]


class Helper:
    """The microphone and speaker process. Audio passes through memory only."""
    def __init__(self, stop, mic):
        native.ensure()
        self._process = subprocess.Popen([str(native.EXE), "talk"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, env=environment(), creationflags=subprocess.CREATE_NO_WINDOW)
        self.told = lambda row: None        # which microphone hears the user, and how loud
        self._lines = queue.Queue()
        threading.Thread(target=self._write, name="pdive-speaker", daemon=True).start()
        self.send(json.dumps({"stop": stop.name, **({"mic": mic} if mic else {})}))

    def _write(self):
        try:
            while (line := self._lines.get()) is not None:
                self._process.stdin.write(line.encode() + b"\n")
                self._process.stdin.flush()
            self._process.stdin.close()
        except OSError:
            pass

    def send(self, line):
        self._lines.put(line)

    def chunks(self):
        for line in self._process.stdout:
            row = json.loads(line)
            if "mic" in row:
                yield base64.b64decode(row["mic"])
            elif "level" in row or "hearing" in row:
                self.told(row)
            elif row.get("code") not in {None, "done"}:
                raise RequestError(row["code"])

    def close(self):
        self._lines.put(None)
        try:
            self._process.wait(2)
        except subprocess.TimeoutExpired:
            self._process.kill()


def _peak(pcm):
    import numpy as np
    return float(np.abs(np.frombuffer(pcm, "<i2").astype("int32")).max(initial=0))/32768


def _level(pcm):
    import numpy as np
    sound = np.frombuffer(pcm, "<i2").astype("float32")
    return float(np.sqrt(np.mean(sound*sound)))/32768 if len(sound) else 0.0


class Voice:
    """Tells a voice from the other sound in the room. That sound is learned from the moments between the words, so music or a fan is soon
    the usual sound here, and a voice stands out from it. Called with each tenth of a second."""
    def __init__(self):
        self._usual, self._last, self.noisy = deque([0.0], 50), deque(maxlen=60), False

    def __call__(self, pcm):
        level, usual = _level(pcm), sorted(self._usual)
        above = 1.6*usual[(len(usual) - 1)*17//20]
        least, self.noisy = max(.004, above), above > .01
        self._last.append(level)
        if level <= least or len(self._last) == 60 and sum(v > least for v in self._last) > 48:       # nobody talks so long without a breath
            self._usual.append(level)
        return level > least


def _clean(value):
    """Live models sometimes leak their thoughts into an argument, between two control marks."""
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if not isinstance(value, str) or "<ctrl" not in value:
        return value
    value = re.sub(r"<ctrl94>.*?(<ctrl95>|$)", "", value, flags=re.S)
    return "\n" if "<ctrl" in value else value         # a line break is refused by the checks


def _whole(value):
    """Function arguments may arrive as 3.0. The checks want 3."""
    if isinstance(value, dict):
        return {k: _whole(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_whole(v) for v in value]
    return int(value) if type(value) is float and value.is_integer() else value


def _letters(text):
    """Letters, digits and the vowel signs of Hindi, which \\w leaves out. One Chinese, Japanese or Korean letter takes as long as three."""
    return sum(3 if "\u3040" <= c <= "\u9fff" or "\uac00" <= c <= "\ud7af" else unicodedata.category(c)[0] in "LMN" for c in text)


def _same(text):
    return re.sub(r"\W", "", text.casefold())


def _known(more, text):
    """Are these words in the text already? Doing them again could press a button twice."""
    a, b = bones(more), bones(text)
    return not a or SequenceMatcher(None, a, b, False).find_longest_match(0, len(a), 0, len(b)).size >= .6*len(a)


def _alike(text, known):
    """The same request, perhaps in other letters? "Gmail kholo" is not "Excel kholo", so the words for what to do say nothing."""
    if _same(text) == _same(known):
        return True
    about = [" ".join(t for t in tokens(said) if t not in POLITE | DOING) for said in (text, known)]
    a, b = map(bones, about)
    if a != b and all(len(names.split()) == 1 for names in about) and about[0].isascii() == about[1].isascii():
        return SequenceMatcher(None, *about, False).ratio() > .82           # two names in the same letters, such as Paint and Photos
    if max(len(a), len(b)) > 2:             # "PC" and "पीसी" are too short to compare
        text, known = about
    a, b = bones(text), bones(known)
    # Two of three letters are also alike in Paint and "नोटपैड". Then the longer name must be alike too, as in Gmail and "जीमेल".
    return _known(text, known) and (len(a) > 3 or a in b or _known(known, text)) or SequenceMatcher(None, a, b, False).ratio() > .65


def _sentences(text):
    return [part for part in re.split(r"(?<=[.।?!])\s+", text.strip()) if part]


def _unheard(sound, letters):
    """The sound after the pause where the known words probably end, or None if there are enough words for the time spoken.

    sound: (a tenth of a second, its peak) pairs."""
    peaks = sorted(peak for _, peak in sound)
    least = max(.03, .2*peaks[-max(1, len(peaks)//20)]) if peaks else 1       # a fifth of the loud moments: above breath and noise
    loud = [n for n, (_, peak) in enumerate(sound) if peak > least]
    if len(loud) < 15 or letters >= LETTERS*len(loud)/10:
        return None
    pauses = [(n, b) for n, (a, b) in enumerate(zip(loud, loud[1:]), 1) if b - a > 3]      # speech before it, and where speech goes on
    if not pauses:
        return None
    spoken = letters/14*10                  # tenths of a second that so many letters usually take
    before, start = min(pauses, key=lambda p: abs(p[0] - spoken))
    return b"".join(chunk for chunk, _ in sound[start-3:loud[-1]+5]) if len(loud) - before >= 5 else None


class Live:
    """hooks: start(goal), note(text), answer(yes) -> str, stop(), heard(text), said(text), quiet_mic(), limited(), ready(), ended(code).

    decide() has the same form as the ordinary provider, which it falls back to. screen(put, stop, busy) may start a video.
    alone(words) tells whether an order needs no other words."""
    def __init__(self, provider, stop, hooks, mic="", helper=Helper, clock=time.monotonic, screen=None,
                 speak=lambda: False, limit=ANSWER_LIMIT, working=lambda: False, known=lambda: (), asking=lambda: None, hints=("hi-IN", "en-IN"),
                 alone=direct.alone, waiting=lambda: False):
        self._provider, self._stop, self._hooks, self._mic, self._helper, self._clock = provider, stop, hooks, mic, helper, clock
        self._screen, self._speak, self._limit, self._working = screen, speak, limit, working
        self._asking, self._began, self._asked = asking, 0.0, ""      # the open yes or no question, when the sentence being heard began, and the last question
        self._hints = list(hints)           # languages the user probably speaks. Empty: the model finds out
        self._names = known                 # of saved tasks: saying one is an order
        self._loop = self._out = None
        self._ready, self._ask, self._want, self._number = threading.Event(), threading.Lock(), None, 0
        self._sent, self._sent_at, self._loud_at, self._said_at = None, 0.0, -9.0, -9.0
        self._acted_at = self._halted_at = -9.0
        self._shown, self._nudge = None, 0.0    # numbers in the window once a step has worked, and when to remind it to call next
        self._chatty = 0                    # when it began to speak instead of answering
        self._ear, self._voiced, self._still = Voice(), 0.0, 9.0    # seconds of voice in this sentence, and since the last of it
        self._talks, self._from = deque(maxlen=3), None     # when the last sentences began, and the one whose words came last
        self.began = None                   # the same for the words that were passed on last. None: not known
        self._spoke_at = self._cut_at = -9.0        # when the last sentence was heard, and when words were taken last
        self._words = ""                    # of the sentence being heard now
        self._loose = ""                    # complete words that nothing was done about yet
        self._spoken = ""                   # the words taken last
        self._open = False                  # has a sentence got no function call yet
        self._alone, self._about, self._strayed = alone, "", 0      # the goal whose steps it was asked for, and answers that were for another
        self._waiting = waiting             # is there an order after the running goal
        self._passed = deque(maxlen=8)      # what was passed on, and when
        self._insists = ""                  # an old request that the model was asked about
        self._news = deque(maxlen=9)        # reports for the model
        self._handle, self._heard_at = None, clock()
        self._voice = deque(maxlen=300)     # the last half minute of sound, only in memory, and its peaks
        self._thread = threading.Thread(target=self._main, name="pdive-live", daemon=True)

    # Any thread

    def start(self):
        self._stop.clear()
        self._thread.start()

    def close(self):
        self._stop.set()

    def report(self, text):
        """Tell the model something P-Dive found or needs. _watch sends it, but not into the middle of a sentence."""
        self._news.append("[P-Dive] " + text[:600])

    def decide(self, rules, request, schema, picture=None):
        """The next steps from the open session, which already saw and heard what led here."""
        if (old := self._want) is not None:         # from a goal that was stopped meanwhile
            old[1].cancel()
        with self._ask:
            quiet = self._let_speak(1.5 if self._ear.noisy or self._waiting() else 4)
            if self._ready.is_set():
                self._number, self._strayed = self._number + 1, 0
                self._about = bones(" ".join([str(request.get("goal", "")), *map(str, request.get("notes_from_user") or ())]))
                worked = bool(request.get("so_far")) and str(request["so_far"][-1].get("result", "")).startswith("done") \
                    and not LEFT.search(str(request.get("goal", ""))) and not request.get("notes_from_user")
                self._shown = {n[0].rstrip(",") for line in request.get("controls", ()) for n in NUMBER.finditer(line.rsplit(" (", 1)[0].split(" ", 1)[-1])} if worked else None
                self._want, self._chatty, self._nudge = (self._number, Future()), 0, 0.0
                self._tell()
                state = ("state", picture, "[STATE] " + json.dumps({"state": self._number, **request}, ensure_ascii=False)
                         + f"\nCall next. Write \"say\" in {request.get('say_in', 'the language of the goal')}."
                         + (f" Steps only for this goal: {str(request['goal'])[-300:]!r}." if request.get("goal") else "")
                         + (" The picture just before this shows only the window, with yellow numbers for x along the top and y down "
                            "the left. Where something has no id, read its x and y from those numbers." if picture else ""), self._number)
                if quiet:
                    self._put(state)
                try:
                    return self._race(self._want[1], (rules, request, schema, picture), None if quiet else state)
                finally:
                    self._want = None
        return self._provider.decide(rules, request, schema, picture)

    def _tell(self):
        while self._news:
            self._put(self._news.popleft())

    def _let_speak(self, longest):
        """A new picture in the middle of a sentence makes the model miss the rest of it, and it mixes up steps and words that come together.
        So let the user finish, and let the model take in what was said. False if they talk on."""
        end = self._clock() + longest
        while self._clock() < end and not self._stop.is_set():
            since = self._clock() - self._loud_at
            if since > 2.5 or since > .8 and not self._unsettled():
                return True
            time.sleep(.05)
        return False

    def _unsettled(self):
        """Was something said just now that nothing was done about yet?"""
        return bool(self._words or self._loose) or self._clock() - 4 < self._spoke_at > max(self._cut_at, self._acted_at)

    def _race(self, live, question, unsent=None):
        """The session usually answers in a second. If it does not, ask the ordinary model too and take the first answer. While the user
        speaks, that one is asked at once: it hears nothing. unsent: the state, which the session gets only if the other model fails."""
        def remind():
            nonlocal unsent
            if self._want:
                self._put(unsent or f"[P-Dive] No steps arrived. Call next now, for state {self._want[0]}.")
            unsent = None
        began = self._clock()
        end = began + (0 if unsent else self._limit)
        while self._clock() < end and not live.done() and not (self._chatty and self._clock() - self._chatty > .5):
            if self._loud_at > began and self._voiced > .3 and not self._ear.noisy:
                break
            wait([live], .05)               # words instead of steps: it seldom recovers fast
        if live.done():
            if live.cancelled():
                raise RequestError("stopped")
            return live.result()
        other, tries = self._second(question), 1
        end = self._clock() + LAST_LIMIT
        while self._clock() < end:
            if live.cancelled():
                raise RequestError("stopped")
            for f in (live, other):
                if f.done() and not f.cancelled() and f.exception() is None:
                    return f.result()
            if other.done():
                if tries < 3 and getattr(other.exception(), "code", "") in {"overloaded", "network"}:
                    # Both are silent for the moment. Remind the session and ask again, instead of only waiting.
                    remind()
                    if not wait([live], .7*tries).done:
                        other, tries = self._second(question), tries + 1
                    continue
                if tries < 9 and getattr(other.exception(), "code", "") == "quota":
                    tries = 9               # only the session is left. Remind it once
                    remind()
                if self._clock() > end - LAST_LIMIT + 8:      # it failed, and the session had its time
                    break
            wait([f for f in (live, other) if not f.done()], .5, FIRST_COMPLETED)
        if other.done() and getattr(other.exception(), "code", "") == "quota" and self._ready.is_set():
            raise RequestError("overloaded")        # only the ordinary model is used up, so ask this session again soon
        return other.result(0) if other.done() else self._provider.decide(*question)

    def _second(self, question):
        """The ordinary model, in its own thread."""
        answer = Future()

        def ask():
            try:
                answer.set_result(self._provider.decide(*question))
            except Exception as exc:
                answer.set_exception(exc)
        threading.Thread(target=ask, name="pdive-second", daemon=True).start()
        return answer

    def _put(self, item):
        if self._loop and self._out:
            try:
                self._loop.call_soon_threadsafe(self._out.put_nowait, item)
            except RuntimeError:            # the session has just ended
                pass

    def _frame(self, jpeg):
        if self._ready.is_set() and self._out.qsize() < 4:      # on a slow line, skip pictures and keep the voice
            self._put(("frame", jpeg))

    def _sound(self, row):
        """For showing only: the microphone that was chosen, and the loudness of the voice in it."""
        if row.get("hearing") and "hearing" in self._hooks:
            self._hooks["hearing"](row["hearing"])
        elif "level" in row and "level" in self._hooks:
            self._hooks["level"](row["level"])

    def _pump(self, helper):
        loudest, began, told = 0.0, self._clock(), False
        try:
            for chunk in helper.chunks():
                peak = _peak(chunk)
                loudest = max(loudest, peak)
                over = self._listen(chunk)
                self._voice.append((chunk, peak))
                if not told and loudest < .003 and self._clock() - began > 40:
                    told = True
                    self._hooks["quiet_mic"]()
                self._put(chunk)
                if over:
                    self._put(("end",))
            self._put(None)
        except RequestError as exc:
            self._put(exc)
        except (OSError, ValueError):
            self._put(RequestError("no_mic"))

    def _listen(self, chunk):
        """Notice when the user speaks. True once a sentence is over and Google has not seen it: with music it hears no silence, and would
        wait for one before it gives the words."""
        long = len(chunk)/32000
        if self._ear(chunk):
            if self._still > PAUSE:         # a new sentence
                self._voiced = 0.0
                self._talks.append(self._clock())
                if self._still > 3:
                    self._voice = deque([*self._voice][-4:], 300)
            self._still, self._voiced, self._loud_at = 0.0, self._voiced + long, self._clock()
            if self._voiced > .15:          # not a knock
                self._spoke_at = self._loud_at
            return False
        self._still += long
        if self._voiced <= .15 or self._still < PAUSE*(1 if self._ear.noisy else 1.5):
            return False
        self._voiced = 0.0
        return max(self._cut_at, 0 if self._ear.noisy else self._said_at) < self._spoke_at

    # The session's own thread

    def _main(self):
        try:
            asyncio.run(self._run())
            code = "ended"
        except RequestError as exc:
            code = exc.code
        except Exception as exc:
            code = self._why(exc)
        self._ready.clear()
        self._hooks["ended"]("stopped" if self._stop.is_set() and code != "auth" else code)

    @staticmethod
    def _why(exc):
        code, words = getattr(exc, "code", None), str(exc).casefold()
        if code in {401, 403} or "api key" in words:
            return "auth"
        if code == 429 or "quota" in words or "exhausted" in words:
            return "quota"
        return "provider" if code in {400, 404, 1007, 1008} else "network"

    async def _run(self):
        """Keep one session open. Google closes it every few minutes, so it is resumed where it was."""
        import google.genai.types           # noqa: F401  slow the first time, so not while audio is waiting
        self._loop, self._out = asyncio.get_running_loop(), asyncio.Queue()
        helper = self._helper(self._stop, self._mic)
        helper.told = self._sound
        threading.Thread(target=self._pump, args=(helper,), name="pdive-mic", daemon=True).start()
        if self._screen:
            # Not during a goal, where each step brings its own picture, and not into the middle of a sentence.
            self._screen(self._frame, self._stop,
                         lambda: self._want is not None or self._working() or self._clock() - self._loud_at < 2)
        failed, self._heard_at = 0, self._clock()
        try:
            while not self._stop.is_set():
                began = self._clock()
                try:
                    if not await self._session(helper):
                        return
                    failed = 0
                except RequestError:
                    raise
                except Exception as exc:
                    if self._why(exc) in {"auth", "provider"} and self._handle is None:
                        raise
                    failed = 1 if self._clock() - began > 30 else failed + 1
                    if failed > 4:
                        raise
                    self._handle = None if failed > 1 else self._handle     # the old conversation may be the problem
                    limited = self._why(exc) == "quota"     # counted per minute
                    if limited:
                        self._hooks["limited"]()
                    for _ in range(400 if limited else min(120, failed*30)):
                        if self._stop.is_set():
                            break
                        await asyncio.sleep(.05)
                finally:
                    self._ready.clear()
        finally:
            helper.close()

    def _config(self):
        return {"response_modalities": ["AUDIO"], "system_instruction": RULES + (SPOKEN if self._speak() else SILENT), "tools": TOOLS,
                "temperature": 0, "input_audio_transcription": {"language_hints": {"language_codes": self._hints}} if self._hints else {},
                "output_audio_transcription": {},
                "session_resumption": {"handle": self._handle} if self._handle else {},
                "realtime_input_config": {"automatic_activity_detection": {"end_of_speech_sensitivity": "END_SENSITIVITY_LOW",
                                                                           "silence_duration_ms": 800}},
                "context_window_compression": {"sliding_window": {}}}

    async def _session(self, helper):
        """One connection. True means Google wants a new one, False that the user or the microphone ended it."""
        async with self._provider.live(self._config()) as session:
            while not self._out.empty():    # sound from before the connection is too old to act on
                item = self._out.get_nowait()
                if item is None or isinstance(item, Exception):
                    self._out.put_nowait(item)
                    break
            if self._clock() - self._said_at > SPOKE_LIMIT:         # the same goes for words
                self._words = self._loose = ""
            self._ready.set()
            self._hooks["ready"]()
            jobs = [asyncio.create_task(job) for job in (self._send(session), self._receive(session, helper), self._watch())]
            try:
                done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
                return all([job.result() for job in done])
            finally:
                self._ready.clear()
                for job in jobs:
                    job.cancel()
                await asyncio.gather(*jobs, return_exceptions=True)

    async def _send(self, session):
        from engines.screen.stream import ruler
        from google.genai import types
        picture = lambda data: types.Blob(data=data, mime_type="image/jpeg")
        while (item := await self._out.get()) is not None:
            if isinstance(item, Exception):
                raise item
            if isinstance(item, str):
                await session.send_realtime_input(text=item)
            elif isinstance(item, bytes):
                await session.send_realtime_input(audio=types.Blob(data=item, mime_type="audio/pcm;rate=16000"))
            elif item[0] == "frame":
                await session.send_realtime_input(video=picture(item[1]))
            elif item[0] == "end":
                await session.send_realtime_input(audio_stream_end=True)        # the next sound opens it again
            else:
                if item[1]:
                    # In one message. A picture sent through the video stream is often read only after the question.
                    await session.send_client_content(turns=types.Content(role="user", parts=[
                        types.Part(inline_data=picture(ruler(item[1]))), types.Part(text=item[2])]), turn_complete=True)
                else:
                    await session.send_realtime_input(text=item[2])
                self._sent, self._sent_at = item[3], self._clock()
        return False

    async def _watch(self):
        ran = False
        while not self._stop.is_set():
            running, question, want = self._working(), self._asking(), self._want
            if want is not None:
                self._heard_at = self._clock()
                if ran and not running:     # its goal was stopped
                    want[1].cancel()
            ran = running
            if self._nudge and self._clock() > self._nudge:
                self._remind()
            self._asked = question or self._asked
            if said := f"{self._loose} {self._words}".strip():
                self._react(said, running, question, self._clock() - max(self._loud_at, self._said_at), WHOLE if self._alone(said) else SLOW)
            if want is None and self._clock() - self._loud_at > .8 and not self._unsettled():
                self._tell()
            if self._clock() - self._heard_at > QUIET_LIMIT:
                raise RequestError("quiet")
            await asyncio.sleep(.05)
        return False

    def _react(self, said, running, question, quiet, slow):
        """Do what need not wait for the model, and what it left undone. quiet: seconds since the last voice or word."""
        if running and quiet > .3 and (says_stop(self._words) or says_stop(said)):
            self._done()
            self._halted_at = self._clock()
            self._hooks["stop"]()
        elif question is not None and quiet > .5 and (yes := next((a for words in (self._words, said)
                                                                   if (a := plain_answer(words, question)) is not None), None)) is not None:
            words, began = self._words or said, self._began         # a bare yes or no
            self._done()
            self._hooks["answer"](yes, " ".join(words.split()), began)
        elif running:
            if quiet > (min(slow, 1) if self._loose and not self._words else slow):
                self._done()
                if words := self._new(" ".join(said.split())):
                    self._pass_on(words, question)
        elif quiet > slow and self._want is None and self._ready.is_set():
            if self._said_at >= self._acted_at and self._clear(said) and not says_stop(said):
                self._done()                # an order, and the model is still thinking about it
                if words := self._new(said):
                    self._begin(words)
            elif quiet > 2*SLOW:
                self._done()                # it had its time, and no order can be seen in them

    def _clear(self, words):
        """Is it plainly an order? With music in the room only a whole one is, since songs hold such words too."""
        return self._alone(words) if self._ear.noisy else for_computer(words)

    def _pass_on(self, words, question):
        """The model was busy with the steps and did nothing about these words. An unneeded note is better than a missed one, but talk in
        the room is no answer to a question, and the words of a song are not worth a new plan."""
        if self._twice(words) or plain_answer(words, self._asked) is not None:
            return
        if self._alone(words) or self._clear(words) and not changes(words):
            self._begin(words)
        elif for_computer(words) or changes(words) or not self._ear.noisy and question is None:
            self._note(words)

    def _since(self):
        """When the user began to say the words that arrive now. One second is too short for a sentence and its way through the net."""
        return None if self._ear.noisy else next((at for at in reversed(self._talks) if self._clock() - at > 1), None)

    def _hear(self, text):
        if not self._words.strip():
            self._began, self._from = self._clock(), self._since()
        self._words += text
        if "partial" in self._hooks:
            self._hooks["partial"](" ".join(self._words.split())[-300:])
        self._open, self._heard_at, self._said_at = True, self._clock(), self._clock()

    def _settle(self):
        """The sentence is complete. It is shown, and kept until something is done about it. Returns its words."""
        words, self._words = " ".join(self._words.split()), ""
        if words:
            self._loose = f"{self._loose} {words}".strip()
            self._spoken, self._cut_at = self._loose, self._clock()
            self._hooks["heard"](words[:600])
        return words

    def _done(self):
        self._settle()
        self._loose, self._open, self._acted_at = "", False, self._clock()

    async def _receive(self, session, helper):
        from google.genai import types
        said = ""
        while True:
            async for event in session.receive():
                again = getattr(event, "session_resumption_update", None)
                if again and again.resumable and again.new_handle:
                    self._handle = again.new_handle
                if getattr(event, "go_away", None):
                    return True
                content = event.server_content
                if content:
                    if content.interrupted:
                        helper.send("clear")
                    if content.input_transcription and content.input_transcription.text:
                        self._hear(content.input_transcription.text)
                    if content.output_transcription and content.output_transcription.text:
                        if self._want and self._sent == self._want[0] and self._clock() - self._sent_at > .4 and not self._speak():
                            self._chatty, said = self._clock(), ""
                            self._sent = None       # it began to speak. Do not wait for the end of the sentence
                            self._nudge = self._clock() + (.4 if self._shown else 0)    # it may be reading out the result
                            if not self._shown:
                                self._remind()
                        said += content.output_transcription.text
                    if (content.output_transcription or content.turn_complete or content.interrupted) and self._chatty and self._want and self._shown \
                            and (result := _read_out(said, self._shown, bool(content.turn_complete or content.interrupted))):
                        self._nudge = 0.0
                        self._answer(self._want, {"status": "answer", "say": result[:300]})
                    for part in (content.model_turn.parts if content.model_turn and self._speak() else None) or ():
                        if part.inline_data and part.inline_data.data:
                            helper.send(base64.b64encode(part.inline_data.data).decode())
                    if content.turn_complete and self._chatty and self._want and (words_only := _finished(said)):
                        # It said that it is finished instead of calling next. That can only end the goal, not act.
                        self._answer(self._want, {"status": "done", "say": words_only[:300]})
                    if content.turn_complete or content.interrupted:
                        self._settle()
                        if said.strip() and self._speak():
                            self._hooks["said"](" ".join(said.split())[:600])
                        said = ""
                    if content.turn_complete and self._want and self._sent == self._want[0] and self._clock() - self._sent_at > .4:
                        # It ended its turn in words instead of calling next. Asking once more is faster than waiting.
                        self._sent = None
                        self._out.put_nowait(f"[P-Dive] No steps arrived. Call next now, for state {self._want[0]}.")
                    elif content.turn_complete and self._open and self._want is None:
                        self._out.put_nowait("[P-Dive] You heard the user but called no function. Call start_task, add_note, answer, "
                                             "stop_task or ignore now, for what they just said.")
                    if content.turn_complete:
                        self._open = False
                if event.tool_call:
                    fresh, waiting = self._settle(), self._loose
                    if not waiting:         # the call is here before the words
                        self._from = self._since()
                    spoken, calls = fresh or (waiting if self._clear(waiting) else ""), event.tool_call.function_calls or ()
                    before, after = self._left_out(waiting, [str((c.args or {}).get("goal") or (c.args or {}).get("note") or "") for c in calls
                                                             if c.name in {"start_task", "add_note"}])
                    for part in before:
                        self._begin(part)
                    done = [(call, self._call(call.name, call.args or {}, spoken)) for call in calls]
                    for part in after:
                        self._begin(part)
                    ignored = self._open and all(result == NOTHING for _, result in done)
                    if any((call.name != "next" or "started" in result) and not result.startswith(AGAIN) for call, result in done):
                        self._done()
                    self._open = ignored
                    await session.send_tool_response(function_responses=[
                        types.FunctionResponse(id=call.id, name=call.name, response={"result": result},
                                               scheduling="INTERRUPT" if ignored or result.startswith(AGAIN) else "SILENT") for call, result in done])

    def _remind(self):
        self._nudge = 0.0
        if self._want and not self._want[1].done():
            self._out.put_nowait(f"[P-Dive] Nobody hears you. Call next now, for state {self._want[0]}.")

    @staticmethod
    def _answer(want, reply):
        try:
            want[1].set_result(json.dumps(reply, ensure_ascii=False))
        except InvalidStateError:           # answered or given up already
            pass

    def _begin(self, text):
        """The model sometimes calls twice for one sentence. Starting again would only lose time."""
        text, self._insists = " ".join(text.split()), ""
        if self._twice(text):
            return "already started, a [STATE] message will follow"
        running, self.began = self._working(), self._from
        self._passed.append((text, self._clock()))
        self._hooks["start"](text[:2000])
        self._check_rest(text)
        return "started: it is done right after the running task" if running else "started, a [STATE] message will follow"

    def _note(self, text):
        self.began = self._from
        self._passed.append((text, self._clock()))
        self._hooks["note"](text[:2000])

    def _twice(self, text):
        """Was this passed on already, and not said again since? Two orders of one sentence may be alike too: then both are in its words."""
        for known, at in [*self._passed]:
            again = self._loud_at > at + .3 and self._said_at > at
            if self._clock() - at < 30 and not again and _alike(text, known):
                said, first = bones(self._spoken), bones(known)
                if first not in said or bones(text) not in said.replace(first, "", 1):
                    return True
        return False

    def _outdated(self, text, heard):
        """The model sometimes gives an older request again instead of what was just said. If it insists, the words were written down wrongly."""
        if not heard or _foreign(text) or text == self._insists or _alike(text, heard) or _alike(heard, text) \
                or not any(_same(text) == _same(known) for known, _ in [*self._passed]):
            return False
        self._insists = text
        return True

    def _left_out(self, spoken, given):
        """Two orders in one breath, and the model passes on only one of them: the whole orders before it, and those after it. If it gave them
        in other words, nothing is known."""
        parts = _sentences(spoken)
        there = [n for n, part in enumerate(parts) if any(_alike(part, known) for known in given)]
        if not there or 1.5*sum(len(bones(parts[n])) for n in there) < sum(map(len, map(bones, given))):
            return [], []
        missing = [n for n, part in enumerate(parts) if n not in there and self._alone(part)]
        return [parts[n] for n in missing if n < there[0]], [parts[n] for n in missing if n > there[0]]

    def _new(self, words):
        """Without the whole orders among them that were passed on already, such as the second of two in one breath."""
        return " ".join(part for part in _sentences(words) if not (self._alone(part) and self._twice(part)))

    def _check_rest(self, text):
        """With a soft voice the live model at times drops the second half of a sentence. Then there are too few words for the
        time the user spoke, and the ordinary model is asked for the missing part only."""
        sound = list(self._voice)
        self._voice.clear()
        if self._ear.noisy or self._spoke_at > self._cut_at:        # the sound holds more than these words
            return
        ask = getattr(self._provider, "rest", None)
        part = _unheard(sound, _letters(text)) if ask else None
        if part is None:
            return
        pcm, since = part, self._clock()

        def work():
            try:
                more = ask(pcm, text)
            except Exception:               # only a second look
                return
            # One word may be a wrong yes to a question, so it is never passed on.
            if len(more.split()) > 1 and "[" not in more and for_computer(more) and not _known(more, text) and self._halted_at < since and not self._stop.is_set():
                self._note(more[:500])
        threading.Thread(target=work, name="pdive-rest", daemon=True).start()

    def _strays(self, args, heard):
        """Are these steps for something else that was said, and not for the goal they were asked for?"""
        given = [s for s in args.get("steps") or () if isinstance(s, dict)]
        said = " ".join(str(s.get(k) or "") for s in given for k in ("text", "what", "to")) + " scroll"*any(s.get("do") == "scroll" for s in given)
        named = {b for b in map(bones, tokens(said)) if len(b) > 2}
        other = {b for b in named if b not in self._about}
        if given and named == other and not self._strayed and heard and self._alone(heard):
            return True                     # they came with a new order, and nothing in them is from the goal
        others = (heard, *(text for text, at in [*self._passed] if self._clock() - at < 20))
        return any(self._alone(words) and any(b in bones(words) for b in other) for words in others)

    def _aside(self, order):
        """Is it a whole order about something else than the running goal? "Calculator band karo" does not end the mail that is written."""
        about = [bones(t) for t in tokens(order) if t not in POLITE | DOING]
        return self._working() and self._alone(order) and not any(len(b) > 1 and b in self._about for b in about)

    def _call(self, name, args, heard=""):
        """The model's words are a request, as if typed. Every check and question still applies."""
        if name == "next":
            want, args = self._want, _clean(_whole(dict(args)))
            if want is None:
                if heard and args.get("steps"):     # a command, answered with steps too early
                    return self._begin(heard) + ". Nothing is done yet: give the steps there"
                return NOTHING
            if args.pop("state", None) != want[0]:
                return "ignored, this is about an older state"
            if self._strayed < 2 and self._strays(args, heard):
                self._strayed += 1
                self._chatty = self._clock() - 1        # so that the ordinary model is asked too. It has heard nothing else
                return AGAIN + f"what the user just said is done later. Call next for state {want[0]}, with steps only for the goal in it"
            self._answer(want, args)
            return "received"
        if self._clock() - self._halted_at < 5 and not heard:
            return "already stopped"        # the user may have asked for something new since then
        if not heard and self._clock() - max(self._loud_at, self._said_at) > SPOKE_LIMIT and name != "ignore":
            return "ignored: nobody has spoken"
        text = _clean(args).get("goal" if name == "start_task" else "note")
        if type(text) is str and self._outdated(text, heard):
            return AGAIN + f"that is an older request. The user has just said: {heard[:300]!r}. Call {name} for what you heard now"
        if name == "start_task" and type(text) is str and text.strip():
            return self._begin(heard if heard and _foreign(text) and not _foreign(heard) else text)
        if name == "add_note" and type(text) is str and text.strip():
            if self._twice(text):
                return "that is the task itself, a [STATE] message will follow"
            self._note(text.strip())
            return "passed on"
        if name == "answer" and type(args.get("yes")) is bool:
            question = self._asking()
            result = "ignored" if question and new_request(heard, question) else self._hooks["answer"](args["yes"], heard, self._began)
            if result.startswith("ignored") and (new_request(heard, question) if question else self._clear(heard) and names_what(heard)):
                return "that was no answer: " + self._begin(heard)
            return result
        if name == "stop_task":
            order = " ".join(part for part in re.split(r"(?<=[,.।!])\s+", heard) if not says_stop(part))
            if order.split() == heard.split() and self._aside(order):
                return self._begin(order)
            self._halted_at = self._clock()
            self._hooks["stop"]()
            return "stopped, and " + self._begin(order) if names_what(order) or self._alone(order) else "stopped"
        named = any(len(bones(n)) > 2 and bones(n) in bones(heard) for n in self._names())
        if name == "ignore" and heard and (self._clear(heard) or named) and not says_stop(heard):
            return self._begin(heard)       # it is too careful at times, and a lost order is worse
        return "ignored" if name == "ignore" else "not understood"
