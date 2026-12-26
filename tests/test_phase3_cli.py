"""The plan commands: generated screen, no key, no provider and no private text in logs."""
import json
import shutil
import socket
import subprocess
import sys

import mss
import pytest

from core import plan
from core.cli import main
from core.settings import ROOT


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("No capture or network allowed")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(mss, "MSS", blocked)
    monkeypatch.setenv("GEMINI_API_KEY", "key-for-unit-test")
    (tmp_path/"config").mkdir()
    shutil.copyfile(ROOT/"config/pdive.toml", tmp_path/"config/pdive.toml")
    return tmp_path


def forbidden(*args):
    pytest.fail("provider unexpectedly initialized")


def events(root):
    return [json.loads(line) for line in (root/"storage/logs/pdive.jsonl").read_text().splitlines()]


def test_real_sample_conversation(workspace, monkeypatch, capsys):
    replies = iter(["माइक कहाँ है", "TEST dabao", "9", "1", ""])
    monkeypatch.setattr("builtins.input", lambda prompt: next(replies))
    assert main(["plan"], root=workspace, factory=forbidden) == 0
    out = capsys.readouterr().out
    assert "USB Microphone" in out and "Yeh number list me nahi hai." in out
    assert "Is control par ek baar click karna" in out and "permission zaroori" in out
    assert "not your real screen" in out and "Koi action nahi liya gaya" in out
    event, = events(workspace)
    assert set(event) == {"time", "operation", "result", "elapsed_ms"}
    assert (event["operation"], event["result"]) == ("plan", "ok")
    assert "TEST" not in json.dumps(event) and "key-for-unit-test" not in out


def test_interrupt_is_reported_as_cancelled(workspace, monkeypatch, capsys):
    def interrupt(prompt):
        raise KeyboardInterrupt
    monkeypatch.setattr("builtins.input", interrupt)
    assert main(["plan"], root=workspace, factory=forbidden) == 1
    assert events(workspace)[0]["result"] == "cancelled"
    assert "Cancelled." in capsys.readouterr().err


def test_demo_outcomes(workspace, capsys):
    assert main(["plan-demo"], root=workspace, factory=forbidden) == 0
    out = capsys.readouterr().out
    assert "made up" in out and "I only follow you" in out and "Screen badal gayi thi" in out


def test_failed_demo_is_not_reported_as_success(workspace, monkeypatch):
    monkeypatch.setattr(plan, "demo", lambda: 1)
    assert main(["plan-demo"], root=workspace, factory=forbidden) == 1


def test_planner_loads_no_cloud_input_or_capture_module():
    code = ("import sys, core.plan; bad = [m for m in sys.modules if m.split('.')[0] in "
            "{'google','providers','mss','httpx2','pyautogui','pynput','win32api'}]; print(bad); sys.exit(bool(bad))")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr


def test_launchers_keep_the_plan_path_away_from_the_key():
    script = (ROOT/"tools/start-pdive.ps1").read_text()
    local, _, cloud = script.partition("key-store.ps1")
    assert '-in @("vision","sample","plan","plan-demo","app","app-check")' in local and "$env:GEMINI_API_KEY=$null" in local
    assert "plan" not in cloud.replace("pdive", "")
