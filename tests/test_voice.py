"""The real Windows recognizer on speech made in memory. Opens no microphone and plays nothing."""
import array
import base64
import subprocess

import pytest

from engines import native
from engines.interruption import StopSignal
from engines.voice import PHRASES


def speech(text, gain):
    """Synthetic speech as 16 kHz mono samples. Made in memory, not played."""
    script = ("Add-Type -AssemblyName System.Speech; $m=New-Object IO.MemoryStream; "
              "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SetOutputToAudioStream($m,"
              "(New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo 16000,'Sixteen','Mono'));"
              f"$s.Speak('{text}'); [Convert]::ToBase64String($m.ToArray())")
    made = subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], capture_output=True, timeout=30)
    samples = array.array("h", base64.b64decode(made.stdout))
    return base64.b64encode(array.array("h", (round(v*gain) for v in samples))).decode()


def heard(**samples):
    stop = StopSignal()
    return native.run("record", {"seconds": 6, "stop": stop.name, "samples": samples}, timeout=20)


def test_the_microphone_that_hears_the_user_is_chosen():
    """The default is silent, one hums, one hears the voice softly. It is picked and made louder, with the first word."""
    import random
    said = speech("open notepad", .04)
    length = len(base64.b64decode(said))//2
    hum = base64.b64encode(array.array("h", (random.Random(1).randint(-300, 300) for _ in range(length*2)))).decode()
    pause = base64.b64encode(bytes(32000) + base64.b64decode(said)).decode()
    reply = heard(broadcast=base64.b64encode(bytes(64000)).decode(), hum=hum, jack=pause)
    assert reply["code"] == "heard" and reply["mic"] == "jack", {k: v for k, v in reply.items() if k != "pcm"}
    pcm = array.array("h", base64.b64decode(reply["pcm"]))
    assert max(map(abs, pcm)) > 3*max(map(abs, array.array("h", base64.b64decode(said))))
    assert len(pcm) > .7*sum(abs(v) > 20 for v in array.array("h", base64.b64decode(said)))
    again = native.run("listen", {"phrases": list(PHRASES), "seconds": 3, "stop": StopSignal().name,
                                  "sample": reply["pcm"]}, timeout=20)
    assert again["text"] == "open notepad"


def test_noise_alone_chooses_no_microphone():
    import random
    hum = base64.b64encode(array.array("h", (random.Random(2).randint(-200, 200) for _ in range(300000)))).decode()
    reply = heard(a=hum, b=base64.b64encode(bytes(64000)).decode())
    assert reply["code"] != "heard" and not reply["mic"]


@pytest.mark.parametrize("said, gain, code", [
    ("open notepad", 1, "heard"), ("notepad kholo", .03, "heard"), ("open notepad", .001, "mic_silent"),
    ("what is the weather today", 1, "nothing_heard")])
def test_real_recognizer_on_synthetic_speech(said, gain, code):
    stop = StopSignal()
    reply = native.run("listen", {"phrases": list(PHRASES), "seconds": 3, "stop": stop.name,
                                  "sample": speech(said, gain)}, timeout=20)
    assert reply["code"] == code, reply
    assert reply["text"] == (said if code == "heard" else "")
