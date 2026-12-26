"""Phase 6: controller, window, voice and launchers. Nothing here clicks, records or speaks."""
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest

from desktop.controller import Controller
from engines.files import Sandbox
from engines.interruption import StopSignal
from engines.voice import PHRASES, Voice, phrases
from engines.planner import interpret
from tests.test_agent import FIELD, FakeDesktop, button, device

ROOT = Path(__file__).resolve().parents[1]


class FakeVoice:
    def __init__(self, heard=("heard", "click TEST", .8, .2), missing=()):
        self.stop, self.heard, self.missing, self.spoken = StopSignal(), heard, missing, []

    def listen(self, labels=()):
        return self.heard

    def speak(self, text, language):
        self.spoken.append((language, text))
        return "no_voice" if language in self.missing else "done"


class Console:
    """Plays the user: answers approvals from `answer`, or leaves them open when it is None."""
    def __init__(self, desktop, tmp_path, answer=True, voice=None):
        self.events, self.answer, self.asking, self.logged = [], answer, threading.Event(), []
        self.c = Controller(desktop, StopSignal(), voice or FakeVoice(), lambda: True, self.emit,
                            sandbox=Sandbox(tmp_path),
                            launch=lambda name: None, browse=lambda *a: None, privacy=lambda: True,
                            log=lambda code, ms, spent=None: self.logged.append(code))

    def emit(self, kind, value):
        self.events.append((kind, value))
        if kind == "ask" and value:
            self.asking.set()
            if self.answer is not None:
                self.c.answer(self.answer)

    def say(self, text):
        self.events.clear()
        self.c.submit(text)
        self.c.join(20)
        return self.of("say")

    def of(self, kind):
        return [value for k, value in self.events if k == kind]


def test_actions_are_off_by_default(tmp_path):
    desktop = FakeDesktop(button())
    user = Console(desktop, tmp_path)
    said = user.say("TEST dabao")
    assert desktop.sent == [] and not user.of("ask") and "Actions allowed" in said[-1]


def test_allowed_action_asks_then_acts_and_logs_only_a_code(tmp_path):
    desktop = FakeDesktop(button(), after=())
    user = Console(desktop, tmp_path)
    user.c.allow_actions = True
    assert "Window me badlav" in user.say("TEST dabao")[-1]
    (question, sensitive), _ = user.of("ask")
    assert '"TEST" (Button' in question and not sensitive
    assert desktop.sent == [("TEST", None)] and user.logged == ["done"]


def test_question_names_the_text_and_warns_about_risky_buttons(tmp_path):
    user = Console(FakeDesktop(button("Delete"), FIELD), tmp_path, answer=False)
    user.c.allow_actions = True
    assert "DRY RUN" not in " ".join(user.say('Name me "नमस्ते" likho'))
    assert '"नमस्ते"' in user.of("ask")[0][0] and "Kya yeh" in user.of("ask")[0][0]
    user.say("Delete dabao")
    assert user.of("ask")[0][1] is True


def test_no_leaves_everything_alone(tmp_path):
    desktop = FakeDesktop(button())
    user = Console(desktop, tmp_path, answer=False)
    user.c.allow_actions = True
    assert "nahi kiya" in user.say("TEST dabao")[-1] and desktop.sent == []
    assert user.of("highlight")[-1] is None


def test_stop_ends_an_open_question(tmp_path):
    desktop = FakeDesktop(button())
    user = Console(desktop, tmp_path, answer=None)
    user.c.allow_actions = True
    user.c.submit("click TEST")
    assert user.asking.wait(5)
    user.c.halt()
    user.c.join(5)
    assert not user.c._worker.is_alive() and desktop.sent == []
    user.c.answer(True)                     # a late click on Approve does nothing
    assert desktop.sent == []


def test_new_goal_replaces_an_open_question(tmp_path):
    desktop = FakeDesktop(button(), FIELD, reply={"code": "done", "acted": True, "verified": True})
    user = Console(desktop, tmp_path, answer=None)
    user.c.allow_actions = True
    user.c.submit("click TEST")
    assert user.asking.wait(5)
    user.answer = True
    user.say('type "hi" in Name')
    assert desktop.sent == [("Name", "hi")]


def test_typed_stop_works_in_three_languages(tmp_path):
    user = Console(FakeDesktop(button()), tmp_path)
    for word in ("stop", "ruko", "रुको"):
        user.say(word)
        assert user.c.stop.is_set()


def test_changed_screen_asks_again(tmp_path):
    desktop = FakeDesktop(button(), after=())
    user = Console(desktop, tmp_path, answer=None)
    user.c.allow_actions = True
    user.c.submit("click TEST")
    assert user.asking.wait(5)
    desktop.targets = (button(x=400),)
    user.asking.clear()
    user.c.answer(True)
    assert user.asking.wait(5)              # the first yes was for the old position
    assert desktop.sent == []
    user.c.answer(True)
    user.c.join(10)
    assert desktop.sent == [("TEST", None)]


def test_choice_between_same_named_buttons(tmp_path):
    desktop = FakeDesktop(button("Save", 100), button("Save", 300))
    user = Console(desktop, tmp_path)
    user.say("Save kahan hai")
    assert len(user.of("options")[0]) == 2
    user.events.clear()
    user.c.choose(2)
    user.c.join(10)
    assert (300, 50, 80, 30) in user.of("highlight")


def test_opening_an_app_does_not_read_a_window(tmp_path):
    desktop = FakeDesktop()
    desktop.error = "window_covered"
    user = Console(desktop, tmp_path, answer=False)
    user.c.allow_actions = True
    assert "nahi kiya" in user.say("notepad kholo")[-1]


def test_no_window_and_unreadable_window_are_explained(tmp_path):
    desktop = FakeDesktop(button())
    desktop.opened = []
    assert "kholiye" in Console(desktop, tmp_path).say("TEST dabao")[-1]
    desktop = FakeDesktop(button())
    desktop.error = "window_unreadable"
    assert "admin" in Console(desktop, tmp_path).say("TEST dabao")[-1]


def test_mic_answer_suggests_a_next_step_without_doing_it(tmp_path):
    desktop = FakeDesktop()
    desktop.devices = [device(muted=True)]
    user = Console(desktop, tmp_path)
    assert "mute hai" in user.say("mera mic kaam nahi kar raha")[-1]
    assert user.of("suggest") == ["mic unmute karo"] and desktop.sent == []


def test_speech_only_fills_the_box(tmp_path):
    desktop = FakeDesktop(button())
    user = Console(desktop, tmp_path)
    user.c.allow_actions = True
    user.c.listen()
    user.c.join(5)
    assert user.of("heard") == ["click TEST"] and desktop.sent == [] and not user.of("ask")


def test_silent_microphone_is_not_blamed_on_the_speaker(tmp_path):
    user = Console(FakeDesktop(), tmp_path, voice=FakeVoice(heard=("mic_silent", "", 0, .0004)))
    user.c.listen()
    user.c.join(5)
    assert "no speech" in user.of("say")[-1] and "Mic level: 0.0%" in user.of("say")[-1] and user.of("suggest") == ["open sound settings"]
    assert user.of("heard") == []


def test_replies_are_spoken_only_when_asked_and_hindi_falls_back(tmp_path):
    voice = FakeVoice(missing={"hi"})
    desktop = FakeDesktop()
    desktop.devices = [device()]
    user = Console(desktop, tmp_path, voice=voice)
    user.say("मेरा माइक काम नहीं कर रहा")
    assert voice.spoken == []
    user.c.speak_replies = True
    user.say("मेरा माइक काम नहीं कर रहा")
    assert [language for language, _ in voice.spoken] == ["hi", "hinglish"]
    assert "Mic" not in voice.spoken[1][1]  # device names are shown, not read aloud


def test_errors_never_show_details(tmp_path):
    desktop = FakeDesktop(button())

    def broken(window):
        raise RuntimeError("private window text")
    desktop.observe = broken
    assert "private" not in " ".join(Console(desktop, tmp_path).say("TEST dabao"))


def test_voice_phrases():
    offered = phrases(["TEST", "नाम", "Save <all>", "TEST"])
    assert "click TEST" in offered and "TEST dabao" in offered and not any("नाम" in p or "<" in p for p in offered)
    for phrase in PHRASES:
        goal = interpret(phrase)
        assert goal.intent != "unknown" and not goal.missing, phrase


def test_voice_requests_carry_a_stop_name():
    calls = []

    def run(command, payload, timeout):
        calls.append((command, payload))
        return {"code": "heard", "text": "ruko", "confidence": .9, "peak": .3} if command == "listen" else {"code": "done"}
    voice = Voice(run)
    assert voice.listen() == ("heard", "ruko", .9, .3) and voice.speak("x"*900, "hinglish") == "done"
    assert all(payload["stop"] == voice.stop.name for _, payload in calls)
    assert len(calls[1][1]["text"]) == 300 and calls[1][1]["language"] == "en"


def test_window_builds_and_handles_every_event(tmp_path):
    import tkinter as tk
    from desktop.app import App

    class NoHotkey:
        armed = False

        def __init__(self, callback, on_open=None):
            pass

        def close(self):
            pass
    root = tk.Tk()
    root.withdraw()
    app = App(root, desktop=FakeDesktop(button()), voice=FakeVoice(), hotkey=NoHotkey)
    assert not app.controller.allow_actions and "Stop key" in app.log.get("1.0", "end")
    for kind, value in [("say", "नमस्ते"), ("heard", "ruko"), ("window", "W"), ("busy", True), ("highlight", (5, 5, 40, 20)),
                        ("highlight", None), ("options", ["a", "b"]), ("suggest", "mic unmute karo"), ("ask", ("Kya karun?", True)), ("ask", None)]:
        getattr(app, "_on_" + kind)(value)
        root.update_idletasks()
        if kind == "ask" and value:
            assert [b["text"] for b in app.choices.winfo_children()] == ["Yes", "No"]
    assert app.entry.get() == "ruko" and "नमस्ते" in app.log.get("1.0", "end")
    app.close()


def test_app_starts_without_network_modules_or_keys():
    env = {k: v for k, v in os.environ.items() if k not in {"GEMINI_API_KEY", "GOOGLE_API_KEY"}}
    code = ("import sys, desktop.app; bad={'google.genai','httpx','requests','urllib3','providers'} & set(sys.modules);"
            "sys.exit(str(bad) if bad else 0)")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**env, "PYTHONUTF8": "1"},
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_the_setup_packs_all_of_the_libraries_and_nothing_private():
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_setup", ROOT/"tools"/"build_setup.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    names = {name for _, name in build.content()}
    ours = {n for n in names if not n.startswith("python/")}
    assert {"desktop/app.py", "config/pdive.toml", "engines/input/Control.cs", *build.HELPERS} <= ours
    assert not [n for n in ours if build.PRIVATE.search(n) or n.startswith((".git", ".venv", "tools"))]
    assert not [n for n in names if n.endswith((".dpapi", ".pyc")) or "/pytest/" in n or "/pip/" in n]
    packages = ROOT/".venv/Lib/site-packages"
    for package in ("anyio", "google/genai", "pydantic", "websockets", "numpy", "PIL", "mss"):
        missing = [p for p in (packages/package).rglob("*.py") if f"python/Lib/site-packages/{p.relative_to(packages).as_posix()}" not in names
                   and "tests" not in p.parts]
        assert not missing, (package, missing[:3])
    assert "python/Lib/site-packages/onnxruntime/capi/onnxruntime_pybind11_state.pyd" in names
    assert not [n for n in names if "/tests/" in n]
    for script in ("tkinter/__init__.py", "asyncio/__init__.py", "wave.py"):
        assert f"python/Lib/{script}" in names


@pytest.mark.skipif(not (ROOT/"P-Dive.exe").exists(), reason="run tools/build-exe.ps1 first")
def test_exe_starts_the_app_hidden_and_exits():
    assert subprocess.run([str(ROOT/"P-Dive.exe"), "--check"], timeout=40).returncode == 0
