"""Hears the pet's name. The user says it five times, and from then on the same words in the same voice are recognized on this PC.

No sound leaves this PC and none is stored: what is kept is the outline of the five sayings, from which no speech can be played."""
import threading

import numpy as np

from engines.voice.live import Helper, Voice, _peak

SAYINGS, BREATH = 5, .45                                    # and the silence in seconds between two of them
RATE, HOP, WIN, BANDS, SHAPE = 16000, 320, 512, 26, 12      # a frame each 20 ms
SHORTEST, LONGEST = .35, 2.2                                # seconds that a name may take
SAME = 1.0                                                  # further apart than this, two sayings are not the same words
STRICT, LOOSE = .64, .84                                    # the limit is never outside of these


def _tables():
    top = lambda f: 2595*np.log10(1 + f/700)
    edges = 700*(10**(np.linspace(top(120), top(7000), BANDS+2)/2595) - 1)
    bins = np.arange(WIN//2+1)*RATE/WIN
    low, mid, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    mel = np.maximum(0, np.minimum((bins-low)/(mid-low), (high-bins)/(high-mid)))
    turn = np.cos(np.pi*np.arange(1, SHAPE+1)[:, None]*(np.arange(BANDS)+.5)/BANDS)*np.sqrt(2/BANDS)
    return np.hanning(WIN), mel.T, turn.T


HANN, MEL, TURN = _tables()


def outline(sound):
    """The shape of the voice in each frame. Loudness is left out, so near and far sound alike."""
    count = (len(sound) - WIN)//HOP + 1
    if count < 1:
        return np.zeros((0, SHAPE), "f4")
    at = np.arange(WIN)[None] + HOP*np.arange(count)[:, None]
    sound = np.append(sound[:1], sound[1:] - .95*sound[:-1])
    power = np.abs(np.fft.rfft(sound[at]*HANN))**2
    return (np.log(power @ MEL + 1e-7) @ TURN).astype("f4")


def _ready(shape):
    """The same microphone colours every frame alike, so the average goes. How it moves is added."""
    shape = (shape - shape.mean(0))*(1 + np.arange(SHAPE)/6)/6
    ahead = np.vstack((shape[2:], shape[-1:], shape[-1:]))
    behind = np.vstack((shape[:1], shape[:1], shape[:-2]))
    return np.hstack((shape, ahead - behind))


def distance(known, heard):
    """How far the end of heard is from the known saying, which may be said up to twice as fast or slow. 0 is the same sound."""
    n = len(known)
    if len(heard) < n*.6:
        return 9.0
    a, b = _ready(known), _ready(heard[-round(n*1.5):]) if len(heard) > n*1.5 else _ready(heard)
    cost = np.sqrt(np.maximum(0, (a*a).sum(1)[:, None] + (b*b).sum(1)[None] - 2*a @ b.T))/3
    m = len(b)
    total, start = cost[0].copy(), np.arange(m)
    for row in cost[1:]:
        ways = np.full((3, m), 1e9)
        ways[0], ways[1, 1:], ways[2, 2:] = total + .12, total[:-1], total[:-2] + .12
        best = ways.argmin(0)
        start = start[np.maximum(np.arange(m) - best, 0)]
        total = ways[best, np.arange(m)] + row
    span = np.arange(m) - start + 1
    ends = np.where(span >= .55*n, total, 1e9)[-4:]
    return float(ends.min()/n)


def _sound(pcm):
    return np.frombuffer(pcm, "<i2").astype("f4")/32768


def trimmed(pcm):
    """One saying without the quiet around it, or None if it is too short or too long for a name."""
    sound = _sound(pcm)
    steps = len(sound)//HOP
    if not steps:
        return None
    level = np.sqrt((sound[:steps*HOP].reshape(steps, HOP)**2).mean(1))
    loud = np.flatnonzero(level > max(.003, .08*np.sort(level)[-max(1, steps//20)]))
    if not len(loud):
        return None
    sound = sound[max(0, loud[0]-1)*HOP:(loud[-1]+2)*HOP + WIN - HOP]
    return outline(sound) if SHORTEST <= len(sound)/RATE <= LONGEST else None


def score(sayings, heard):
    """The second best of them, so that one odd saying neither opens nor closes the door."""
    near = sorted(distance(s, heard) for s in sayings)
    return near[min(1, len(near)-1)]


def limit(sayings):
    """How near is near enough: a little more than the sayings differ among themselves, and less than the same voice played backwards."""
    apart = [score(sayings[:n] + sayings[n+1:], s) for n, s in enumerate(sayings)]
    other = min(score(sayings, s[::-1]) for s in sayings)
    return float(np.clip(min(max(apart)*1.2, other*.9), STRICT, LOOSE))


class Ear:
    """Called with each piece of sound. True when the name was just said."""
    def __init__(self, sayings):
        self._sayings, self._limit = [np.asarray(s, "f4") for s in sayings], limit(sayings)
        self._keep = round(max(map(len, sayings))*1.6) + 5
        self._least = max(2, round(min(map(len, sayings))*HOP/RATE*10*.5))      # tenths of a second with a voice
        self._voice, self._rest, self._shape, self._loud, self._pause = Voice(), np.zeros(0, "f4"), np.zeros((0, SHAPE), "f4"), [], 0

    def __call__(self, pcm):
        sound = np.concatenate((self._rest, _sound(pcm)))
        fresh = outline(sound)
        self._rest = sound[len(fresh)*HOP:]
        self._shape = np.vstack((self._shape, fresh))[-self._keep:]
        self._loud = [*self._loud, self._voice(pcm)][-20:]
        self._pause = max(0, self._pause - 1)
        if self._pause or sum(self._loud) < self._least or not any(self._loud[-3:]):
            return False
        if score(self._sayings, self._shape) > self._limit:
            return False
        self._pause, self._loud = 15, []
        return True


class _Listener:
    def __init__(self, stop, hooks, mic="", helper=Helper):
        self._stop, self._hooks, self._mic, self._helper = stop, hooks, mic, helper
        self._thread = threading.Thread(target=self._main, name="pdive-name", daemon=True)

    def start(self):
        self._stop.clear()
        self._thread.start()

    def close(self):
        self._stop.set()

    def join(self, timeout=None):
        self._thread.join(timeout)

    def _main(self):
        helper, code = None, "ended"
        try:
            helper = self._helper(self._stop, self._mic)
            self._listen(helper)
        except Exception:                   # unplugged, or taken by another program
            code = "no_mic"
        finally:
            if helper:
                helper.close()
            self._hooks["ended"]("stopped" if self._stop.is_set() else code)


class Wake(_Listener):
    """Waits for the name. hooks: woken(), ended(code)."""
    def __init__(self, sayings, stop, hooks, **more):
        super().__init__(stop, hooks, **more)
        self._ear = Ear(sayings)

    def _listen(self, helper):
        for chunk in helper.chunks():
            if self._stop.is_set():
                return
            if self._ear(chunk):
                self._hooks["woken"]()
                return


class Lesson(_Listener):
    """Learns the name. hooks: level(value), said(count), again(why), learned(sayings), ended(code)."""
    def _listen(self, helper):
        from engines.voice.turns import sentences
        known = []

        def chunks():
            for chunk in helper.chunks():
                if self._stop.is_set():
                    return
                yield chunk
        for kind, value in sentences(chunks(), BREATH):
            if kind == "level":
                self._hooks["level"](value)
                continue
            shape = trimmed(value)
            if shape is None:
                self._hooks["again"]("length")
            elif len(known) == 1 and distance(known[0], shape) > SAME:
                known = [shape]             # nobody knows which of the two was right, so the newer one counts
                self._hooks["again"]("different")
                self._hooks["said"](1)
            elif len(known) > 1 and score(known, shape) > SAME:
                self._hooks["again"]("different")
            else:
                known.append(shape)
                self._hooks["said"](len(known))
                if len(known) == SAYINGS:
                    self._hooks["learned"](known)
                    return


def save(sayings, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".new")
    with open(fresh, "wb") as out:
        np.savez_compressed(out, *sayings)
    fresh.replace(path)


def load(path):
    """The sayings, or None if there are none that can be used."""
    try:
        with np.load(path, allow_pickle=False) as kept:
            sayings = [kept[name] for name in kept.files]
    except (OSError, ValueError, EOFError, KeyError, __import__("zipfile").BadZipFile):
        return None
    good = len(sayings) == SAYINGS and all(s.ndim == 2 and s.shape[1] == SHAPE and len(s) > 5 and np.isfinite(s).all() for s in sayings)
    return sayings if good else None
