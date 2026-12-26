"""Phases 4 and 5: adapters, executor and the acting loop. Fakes only, no input is ever sent."""
from dataclasses import replace
import json
import time

import pytest

from core.contracts import Intent, Observation, StepStatus, Target
from core.plan import REASONS
from core import messages
from engines import apps, diagnostics, native
from engines.browser import open_page
from engines.files import FileError, Sandbox, prepare
from engines.input import Desktop, ObserveError, Window
from engines.interruption import Hotkey, StopSignal
from engines.orchestrator import DryRun
from engines.orchestrator.agent import Agent
from engines.orchestrator.executor import Executor, Outcome
from engines.planner import RECIPES, interpret
from engines.recovery import may_retry
from engines.tools import ALLOWED, REGISTRY
from engines.vision.observe import relocate

WINDOW = Window("Test", (1, 2, "3"))


def button(label="TEST", x=100, **changes):
    values = dict(ref=f"f:{label}:{x}", role="Button", label=label, source="Windows", box=(x, 50, 80, 30),
                  enabled=True, native=(42, x))
    return Target(**{**values, **changes})


FIELD = button("Name", 300, role="Text field", editable=True)


class FakeDesktop:
    def __init__(self, *targets, reply=None, after=None):
        self.targets, self.reply, self.after = targets, reply or {"code": "done", "acted": True}, after
        self.sent, self.focused, self.error, self.window = [], 0, None, WINDOW.token
        self.opened = [WINDOW]
        self.devices, self.looks = [], 0

    def windows(self):
        return list(self.opened)

    def observe(self, window):
        if self.error:
            raise ObserveError(self.error)
        self.looks += 1                     # like the real thing, every look hands out new refs
        targets = tuple(replace(t, ref=f"{self.looks}:{i}") for i, t in enumerate(self.targets))
        return Observation(str(self.looks), time.monotonic(), (0, 0, 800, 600), targets, self.window)

    def focus(self, window):
        self.focused += 1

    def act(self, window, target, stop, text=None):
        self.sent.append((target.label, text))
        reply = self.reply.pop(0) if isinstance(self.reply, list) else self.reply
        if reply["acted"] and self.after is not None:
            self.targets = self.after
        return reply

    def audio(self):
        return {"code": "ok", "acted": False, "devices": self.devices}

    def unmute(self, stop):
        self.sent.append(("unmute", None))
        return {"code": "done", "acted": True, "verified": True}


class Rig:
    def __init__(self, desktop, tmp_path, *, armed=True, approve=True, **options):
        self.desktop, self.stop, self.asked, self.shown, self.launched = desktop, StopSignal(), [], [], []
        self.session = DryRun(lambda: desktop.observe(WINDOW))

        def ask(step, view):
            self.asked.append(step.tool)
            assert step.target is None or view.get(step.target), "the question must be about something on screen"
            return approve(self) if callable(approve) else approve
        self.executor = Executor(
            desktop, self.stop, lambda: armed, window=lambda: WINDOW, show=self.shown.append,
            sandbox=Sandbox(prepare(tmp_path)), launch=self.launched.append, browse=lambda *a: None, privacy=lambda: True)
        self.agent = Agent(self.session, self.executor, ask, self.stop, **options)

    def run(self, goal):
        decision = self.session.submit(goal)
        assert decision.kind == "plan", decision.reason
        return self.agent.run(decision)


@pytest.fixture(autouse=True)
def no_real_input(monkeypatch):
    real = native.run

    def guarded(command, payload=None, timeout=8):
        assert command not in {"act", "unmute", "listen", "speak"}, "a test reached the real helper"
        return real(command, payload, timeout)
    monkeypatch.setattr(native, "run", guarded)


# Understanding the new goals

@pytest.mark.parametrize("text, intent, params", [
    ('type "hello" in Name', Intent.TYPE, {"text": "hello"}),
    ('Name me "नमस्ते दुनिया" likho', Intent.TYPE, {"text": "नमस्ते दुनिया"}),
    ('"नमस्ते" लिखो', Intent.TYPE, {"text": "नमस्ते"}),
    ("move note.txt to Done", Intent.MOVE_FILE, {"file": "note.txt", "folder": "Done"}),
    ("note.txt ko Done me daalo", Intent.MOVE_FILE, {"file": "note.txt", "folder": "Done"}),
    ("note.txt को Done में डालो", Intent.MOVE_FILE, {"file": "note.txt", "folder": "Done"}),
    ("notepad kholo", Intent.OPEN_APP, {"app": "Notepad"}),
    ("open sound settings", Intent.OPEN_APP, {"app": "Sound settings"}),
    ("test.html kholo", Intent.OPEN_PAGE, {"file": "test.html"}),
    ("mic unmute karo", Intent.UNMUTE_MIC, {}),
    ("माइक अनम्यूट करो", Intent.UNMUTE_MIC, {}),
])
def test_new_goals(text, intent, params):
    goal = interpret(text)
    assert (goal.intent, dict(goal.params), goal.missing, goal.negated) == (intent, params, "", False)


@pytest.mark.parametrize("text", ["don't open notepad", 'do not type "x"', "note.txt ko Done me mat daalo", "note.txt को Done में मत डालो",
                                  "mic unmute mat karo"])
def test_negated_actions_plan_nothing(text, tmp_path):
    decision = Rig(FakeDesktop(FIELD), tmp_path).session.submit(text)
    assert decision.plan is None and decision.reason == "negated"


@pytest.mark.parametrize("text, reason", [
    ("type hello", "need_quotes"), ("open photoshop", "unknown_app"), ("open https://example.com", "unknown_app"),
    ('type "x"', "no_field")])
def test_missing_details_become_questions(text, reason, tmp_path):
    assert Rig(FakeDesktop(button()), tmp_path).session.submit(text).reason == reason
    assert reason in REASONS


def test_private_text_stays_out_of_repr_and_provider_requests(tmp_path):
    seen = []

    class Spy:
        def propose(self, request):
            seen.append(request)
            return {"steps": [{"tool": "type_text", "args": {"target": request["targets"][0]["ref"]}}]}
    from engines.planner import Planner
    decision = DryRun(lambda: FakeDesktop(FIELD).observe(WINDOW), Planner(Spy())).submit('type "my secret"')
    assert dict(decision.plan.steps[0].args)["text"] == "my secret"
    assert "secret" not in repr(decision) and "secret" not in json.dumps(seen)


def test_provider_cannot_choose_the_text(tmp_path):
    from engines.planner import Planner

    class Bad:
        def propose(self, request):
            return {"steps": [{"tool": "type_text", "args": {"target": request["targets"][0]["ref"], "text": "evil"}}]}
    decision = DryRun(lambda: FakeDesktop(FIELD).observe(WINDOW), Planner(Bad())).submit('type "good"')
    assert decision.reason == "invalid_plan" and decision.plan is None


def test_every_tool_has_a_handler_and_every_change_needs_approval(tmp_path):
    rig = Rig(FakeDesktop(), tmp_path)
    assert set(rig.executor._handlers) == set(REGISTRY)
    assert {name for names in ALLOWED.values() for name in names} >= {n for names in RECIPES.values() for n in names}
    assert all(tool.needs_approval for tool in REGISTRY.values() if tool.risk != "read")
    assert not [name for name in REGISTRY if any(word in name for word in ("delete", "install", "shell", "send"))]


# The acting loop

def test_click_runs_once_after_approval_and_reports_the_response(tmp_path):
    desktop = FakeDesktop(button(), after=(button(), button("Clicked", 500, role="Text")))
    rig = Rig(desktop, tmp_path)
    report = rig.run("click TEST")
    assert report.code == "done" and rig.asked == ["activate_target"]
    assert desktop.sent == [("TEST", None)] and desktop.focused == 1
    assert [s.status for s in report.steps] == [StepStatus.COMPLETED]*2
    assert rig.shown == [(100, 50, 80, 30), None]       # highlight removed before the click


def test_click_without_a_visible_change_is_never_called_done_or_repeated(tmp_path):
    desktop = FakeDesktop(button())
    report = Rig(desktop, tmp_path).run("click TEST")
    assert report.code == "unverified" and report.steps[-1].status is StepStatus.UNVERIFIED
    assert len(desktop.sent) == 1


@pytest.mark.parametrize("answer", [False, None, "yes", 1])
def test_only_a_real_yes_counts(answer, tmp_path):
    desktop = FakeDesktop(button())
    report = Rig(desktop, tmp_path, approve=lambda rig: answer).run("click TEST")
    assert report.code == "declined" and desktop.sent == []


def test_no_input_without_a_working_stop_key(tmp_path):
    desktop = FakeDesktop(button())
    assert Rig(desktop, tmp_path, armed=False).run("click TEST").code == "no_stop"
    assert desktop.sent == []


def test_stop_during_approval_wins_over_yes(tmp_path):
    desktop = FakeDesktop(button())

    def stop_then_yes(rig):
        rig.stop.set()
        return True
    report = Rig(desktop, tmp_path, approve=stop_then_yes).run("click TEST")
    assert report.code == "stopped" and desktop.sent == []


def test_cancel_during_approval_drops_the_plan(tmp_path):
    desktop = FakeDesktop(button())

    def cancel(rig):
        rig.session.cancel()
        return True
    assert Rig(desktop, tmp_path, approve=cancel).run("click TEST").code != "done"
    assert desktop.sent == []


@pytest.mark.parametrize("change", ["moved", "disabled", "renamed", "replaced", "other_window"])
def test_change_during_approval_never_uses_the_old_answer(change, tmp_path):
    desktop = FakeDesktop(button())

    def alter(rig):
        if change == "other_window":
            desktop.window = "9:9:9"
        else:
            desktop.targets = {"moved": (button(x=400),), "disabled": (button(enabled=False),),
                               "renamed": (button("Delete all"),), "replaced": (button(native=(7, 7)),)}[change]
        return True
    report = Rig(desktop, tmp_path, approve=alter).run("click TEST")
    assert report.code == "question" and (report.question.plan is None or report.question.replanned)
    assert desktop.sent == []


def test_transient_refusal_is_retried_once_only_when_nothing_was_sent(tmp_path):
    busy = {"code": "busy", "acted": False}
    desktop = FakeDesktop(button(), reply=[busy, {"code": "done", "acted": True}], after=())
    assert Rig(desktop, tmp_path).run("click TEST").code == "done" and len(desktop.sent) == 2
    desktop = FakeDesktop(button(), reply=[busy, busy, busy])
    assert Rig(desktop, tmp_path).run("click TEST").code == "busy" and len(desktop.sent) == 2
    assert not may_retry(Outcome("busy", acted=True), 0) and not may_retry(Outcome("timeout"), 0)


@pytest.mark.parametrize("code", ["timeout", "error", "takeover", "stopped", "not_foreground"])
def test_unknown_result_after_input_is_partial_and_not_repeated(code, tmp_path):
    desktop = FakeDesktop(button(), reply={"code": code, "acted": True})
    report = Rig(desktop, tmp_path).run("click TEST")
    assert report.code == "partial" and len(desktop.sent) == 1
    assert report.steps[-1].status in {StepStatus.UNVERIFIED, StepStatus.CANCELLED}


def test_closed_window_after_a_click_counts_as_a_response(tmp_path):
    desktop = FakeDesktop(button("Close", 100))
    act = desktop.act

    def close(*args):
        desktop.error = "window_gone"
        return act(*args)
    desktop.act = close
    assert Rig(desktop, tmp_path).run("click Close").code == "done"


def test_time_budget_excludes_waiting_for_the_user(tmp_path):
    now = [0.0]
    desktop = FakeDesktop(button(), after=())

    def slow(rig):
        now[0] += 500
        return True
    assert Rig(desktop, tmp_path, approve=slow, clock=lambda: now[0]).run("click TEST").code == "done"

    def tick():
        now[0] += 40
        return now[0]
    assert Rig(FakeDesktop(button()), tmp_path, clock=tick).run("click TEST").code == "timeout"


def test_typing_uses_the_helper_verdict(tmp_path):
    desktop = FakeDesktop(FIELD, reply={"code": "done", "acted": True, "verified": True})
    assert Rig(desktop, tmp_path).run('type "नमस्ते" in Name').code == "done"
    assert desktop.sent == [("Name", "नमस्ते")]
    desktop.reply = {"code": "done", "acted": True, "verified": False}
    assert Rig(desktop, tmp_path).run('type "x"').code == "unverified"


# Files and pages

def test_file_move_is_verified_and_never_overwrites(tmp_path):
    rig = Rig(FakeDesktop(), tmp_path)
    content = (tmp_path/"note.txt").read_bytes()
    assert rig.run("move note.txt to Done").code == "done"
    assert (tmp_path/"Done"/"note.txt").read_bytes() == content and not (tmp_path/"note.txt").exists()
    (tmp_path/"note.txt").write_text("other")
    assert rig.run("move note.txt to Done").code == "file_exists"
    assert (tmp_path/"note.txt").read_text() == "other" and (tmp_path/"Done"/"note.txt").read_bytes() == content


@pytest.mark.parametrize("name", ["", ".", "..", "../a.txt", "a/b.txt", "a\\b.txt", "C:a.txt", "note.txt:x", "a\n.txt",
                                  "note.txt ", "a*.txt"])
def test_names_outside_the_folder_are_refused(name, tmp_path):
    with pytest.raises(FileError):
        Sandbox(prepare(tmp_path)).path(name)


def test_junction_cannot_leave_the_folder(tmp_path):
    import _winapi
    root, outside = prepare(tmp_path/"box"), tmp_path/"outside"
    outside.mkdir()
    _winapi.CreateJunction(str(outside), str(root/"Link"))
    with pytest.raises(FileError):
        Sandbox(root).move("note.txt", "Link")
    assert (root/"note.txt").exists() and not list(outside.iterdir())


def test_prepare_keeps_existing_files(tmp_path):
    (tmp_path/"note.txt").write_text("mine")
    prepare(tmp_path)
    assert (tmp_path/"note.txt").read_text() == "mine"


def test_only_local_html_opens(tmp_path):
    box, opened = Sandbox(prepare(tmp_path)), []
    open_page("test.html", box, opened.append)
    assert opened == [str(tmp_path/"test.html")]
    for name in ("note.txt", "missing.html", "https://example.com"):
        with pytest.raises(FileError):
            open_page(name, box, opened.append)
    assert len(opened) == 1


def test_open_app_is_confirmed_by_a_new_window(tmp_path, monkeypatch):
    desktop = FakeDesktop()
    rig = Rig(desktop, tmp_path)
    monkeypatch.setattr(rig.stop, "wait", lambda seconds: False)
    assert rig.run("notepad kholo").code == "unverified" and rig.launched == ["Notepad"]
    desktop.opened = [WINDOW]
    rig.executor._launch = lambda name: desktop.opened.append(Window("Notepad", (5, 6, "7")))
    assert rig.run("notepad kholo").code == "done"


def test_app_list_is_fixed_and_drops_keys(monkeypatch):
    started = []
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setattr(apps.subprocess, "Popen", lambda args, **kw: started.append((args, kw["env"])))
    apps.launch("Notepad")
    (args, env), = started
    assert len(args) == 1 and args[0].lower().endswith("notepad.exe") and "GEMINI_API_KEY" not in env
    with pytest.raises(KeyError):
        apps.launch("cmd")


# Microphone

def device(**changes):
    return {"name": "Mic", "state": 1, "muted": False, "level": 80, "preferred": True, **changes}


@pytest.mark.parametrize("devices, allowed, finding", [
    ([], True, "mic_none"), ([device(state=8)], True, "mic_none"), ([device()], False, "mic_blocked"),
    ([device(preferred=False)], True, "mic_no_default"), ([device(muted=True)], True, "mic_muted"),
    ([device(level=0)], True, "mic_level_zero"), ([device(), device(preferred=False)], True, "mic_several"),
    ([device()], True, "mic_ok"), ([device()], None, "mic_ok")])
def test_microphone_findings(devices, allowed, finding):
    code, suggestion, _ = diagnostics.conclude(devices, allowed)
    assert code == finding and code in messages.FINDINGS
    for language in messages.LANGUAGES:     # each suggestion must be a goal the planner knows
        goal = interpret(messages.pick(messages.SUGGESTIONS[suggestion], language))
        assert goal.intent in {Intent.OPEN_APP, Intent.UNMUTE_MIC} and not goal.missing


def test_diagnosis_reads_without_asking(tmp_path):
    desktop = FakeDesktop()
    desktop.devices = [device(muted=True)]
    rig = Rig(desktop, tmp_path)
    report = rig.run("mera mic kaam nahi kar raha")
    assert report.code == "done" and rig.asked == [] and desktop.sent == []
    assert report.facts == {"devices": desktop.devices, "allowed": True}


# Window reading

def snapshot(*rows, uncovered=True):
    return {"code": "ok", "acted": False, "box": [0, 0, 800, 600], "uncovered": uncovered, "skipped": 0,
            "rows": [{"id": [42, i], "type": kind, "name": name, "enabled": True, "box": [10, y, 80, 30],
                      "editable": kind == "Text field"} for i, (kind, name, y) in enumerate(rows)]}


def test_window_controls_become_certain_targets():
    desktop = Desktop(run=lambda *a, **k: snapshot(("Button", "Save", 100), ("Text field", "", 200), ("Button", "", 300)))
    view = desktop.observe(WINDOW)
    assert [(t.role, t.label, t.uncertain, t.editable) for t in view.targets] == [
        ("Button", "Save", False, False), ("Text field", "", False, True)]
    assert view.window == WINDOW.token


def test_act_sends_the_exact_native_name():
    calls = []

    def run(command, payload=None, timeout=8):
        calls.append((command, payload))
        return snapshot(("Button", "Save  \u202eall", 100)) if command == "snapshot" else {"code": "done", "acted": True}
    desktop, stop = Desktop(run=run), StopSignal()
    target, = desktop.observe(WINDOW).targets
    desktop.act(WINDOW, target, stop)
    payload = calls[-1][1]
    assert target.label == "Save all" and payload["name"] == "Save  \u202eall"
    assert (payload["action"], payload["stop"]) == ("invoke", stop.name)


def test_covered_window_is_not_read_by_ocr():
    def grab(box):
        raise AssertionError("pixels of a covered window were read")
    desktop = Desktop(run=lambda *a, **k: snapshot(("Button", "Close", 5), uncovered=False), grab=grab)
    with pytest.raises(ObserveError, match="window_covered"):
        desktop.observe(WINDOW)


def test_only_ocr_boxes_may_shift_slightly():
    view = FakeDesktop(button()).observe(WINDOW)
    old = button(source="OCR", native=())
    shifted = replace(old, ref="n", box=(102, 50, 80, 30))
    assert relocate(old, view, replace(view, targets=(shifted,))) is shifted
    assert relocate(old, view, replace(view, targets=(replace(old, box=(110, 50, 80, 30)),))) is None
    assert relocate(button(), view, replace(view, targets=(replace(button(), box=(102, 50, 80, 30)),))) is None


# Helper protocol and stop

def test_helper_reply_parsing():
    assert native.parse(b'{"acting":true}\n{"code":"done"}') == {"code": "done", "acted": True}
    assert native.parse(b'{"acting":true}\n', timed_out=True) == {"code": "timeout", "acted": True}
    assert native.parse(b"garbage\n") == {"code": "error", "acted": False}


def test_stop_reaches_the_real_helper_before_any_input(monkeypatch):
    monkeypatch.undo()                      # the real helper, but it must refuse at its first check
    stop = StopSignal()
    stop.set()
    target = {"window": {"hwnd": 0, "pid": 0, "start": "0"}, "action": "point", "box": [0, 0, 1, 1]}
    assert native.run("act", {**target, "stop": stop.name}) == {"code": "stopped", "acted": False}
    assert native.run("act", {**target, "stop": "Local\\PDive.missing"}) == {"code": "no_stop", "acted": False}
    stop.clear()
    assert native.run("act", {**target, "stop": stop.name}) == {"code": "gone", "acted": False}


def test_hotkey_thread_calls_back_without_a_key_press():
    import ctypes
    import threading
    pressed = threading.Event()
    hotkey = Hotkey(pressed.set)
    if not hotkey.armed:
        pytest.skip("another program owns Ctrl+Alt+X")
    ctypes.WinDLL("user32").PostThreadMessageW(hotkey._id, 0x0312, 1, 0)
    assert pressed.wait(2)
    hotkey.close()
    assert not hotkey.armed


def test_every_failure_code_has_words_in_three_languages():
    codes = {"done", "responded", "unverified", "partial", "declined", "stopped", "takeover", "timeout", "busy", "covered",
             "gone", "not_foreground", "changed", "disabled", "password", "not_editable", "window_gone", "no_window",
             "window_unreadable", "window_covered", "no_stop", "unavailable", "outside_folder", "file_missing",
             "folder_missing", "file_exists", "file_locked", "error", "no_mic", "mic_silent", "nothing_heard", "no_recognizer"}
    assert codes <= set(messages.RESULTS)
    for texts in (*messages.RESULTS.values(), *messages.FINDINGS.values()):
        assert len(texts) == 3 and all(texts)
