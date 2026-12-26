"""Push-to-talk and speech with the engines already in Windows. This module sends no audio anywhere and saves none."""
import base64
import re

from engines import native
from engines.interruption import StopSignal

# The installed recognizer is English, so it can only match phrases it was given.
PHRASES = (
    "stop", "ruko", "my microphone is not working", "mera mic kaam nahi kar raha", "where is the microphone",
    "unmute the mic", "mic unmute karo", "open notepad", "notepad kholo", "open calculator", "calculator kholo",
    "open sound settings", "sound settings kholo", "open microphone settings", "click it", "ise dabao")


def phrases(labels):
    """Fixed phrases plus the plain English labels now on screen."""
    spoken = dict.fromkeys(label for label in labels if re.fullmatch(r"[A-Za-z][A-Za-z0-9 ]{0,30}", label))
    names = list(spoken)[:60]
    return [*PHRASES, *(f"click {n}" for n in names), *(f"{n} dabao" for n in names), *(f"where is {n}" for n in names)]


class Voice:
    def __init__(self, run=native.run):
        self._run = run
        self.stop = StopSignal()
        self.mic = ""                       # a name from mics(), or empty for the Windows default

    def listen(self, labels=(), seconds=8):
        """Return (code, text, confidence, loudest sample from 0 to 1). The caller shows the text before use."""
        self.stop.clear()
        reply = self._run("listen", {"phrases": phrases(labels), "seconds": seconds, "stop": self.stop.name,
                                      **self._chosen()}, timeout=seconds + 6)
        return reply["code"], reply.get("text", ""), reply.get("confidence", 0), reply.get("peak", 0)

    def _chosen(self):
        return {"mic": self.mic} if self.mic else {}

    def mics(self):
        return [name for name in dict.fromkeys(self._run("mics").get("names", ())) if name]

    def levels(self, seconds=5):
        """Loudest sample per microphone while the user speaks. Nothing is kept."""
        self.stop.clear()
        return self._run("levels", {"seconds": seconds, "stop": self.stop.name}, timeout=seconds + 6).get("peaks", {})

    def record(self, seconds=20):
        """One spoken request as (code, 16 kHz PCM, loudest sample). Ends by itself after a pause."""
        self.stop.clear()
        reply = self._run("record", {"seconds": seconds, "stop": self.stop.name, **self._chosen()}, timeout=seconds + 8)
        return reply["code"], base64.b64decode(reply.get("pcm") or ""), reply.get("peak", 0)

    def speak(self, text, language):
        """Hindi script needs a Hindi voice. Hinglish is read by the English one."""
        self.stop.clear()
        return self._run("speak", {"text": text[:300], "language": "hi" if language == "hi" else "en",
                                   "stop": self.stop.name}, timeout=40)["code"]
