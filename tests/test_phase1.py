import json
import shutil
from dataclasses import replace

import httpx2 as http
import pytest

from core.audit import Audit
from core.cli import main
from core.contracts import RequestError
from core.settings import ROOT, ConfigError, load
from providers.gemini import Gemini


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_MODEL", "GOOGLE_GENAI_USE_VERTEXAI"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / "config").mkdir()
    shutil.copyfile(ROOT/"config/pdive.toml", tmp_path/"config/pdive.toml")
    return tmp_path


def test_local_by_default(workspace, capsys):
    def forbidden(*args):
        pytest.fail("provider unexpectedly initialized")
    assert main([], root=workspace, factory=forbidden) == 0
    assert "Offline check" in capsys.readouterr().out
    assert main(["ping"], root=workspace, factory=forbidden) == 2
    log = (workspace/"storage/logs/pdive.jsonl").read_text().splitlines()
    assert [json.loads(line)["result"] for line in log] == ["ok","missing_key"]


@pytest.mark.parametrize("model", ["../test", "https://example.org", "gemini-a/b", ""])
def test_model_validation(model):
    with pytest.raises(ConfigError):
        load(env={"GEMINI_MODEL":model})


@pytest.mark.parametrize("value", ["true", "0", "999999", '"35"', "bad toml"])
def test_bad_config(workspace, value, capsys):
    path = workspace/"config/pdive.toml"
    path.write_text(path.read_text().replace("timeout_seconds = 35", "timeout_seconds = " + value))
    assert main([], root=workspace) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_text_and_ping_through_real_sdk_offline(workspace, monkeypatch, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", "key-for-unit-test")
    monkeypatch.setattr("builtins.input", lambda prompt: "नमस्ते P-Dive")
    calls = []

    def handle(request):
        calls.append(request)
        reply = "OK" if len(calls) == 1 else "नमस्ते!\x1b[0m"
        return http.Response(200, json={"candidates":[{"content":{"parts":[{"text":reply}]}}]})

    def factory(settings,key):
        return Gemini(settings,key,transport=http.MockTransport(handle))

    assert main(["ping"], root=workspace, factory=factory) == 0
    assert main(["ask"], root=workspace, factory=factory) == 0
    assert len(calls) == 2
    assert all(c.url.host == "generativelanguage.googleapis.com" for c in calls)
    assert all(c.url.path == "/v1/models/gemini-3.5-flash-lite:generateContent" for c in calls)
    assert json.loads(calls[1].content)["contents"][0]["parts"][0]["text"] == "नमस्ते P-Dive"
    out = capsys.readouterr().out
    assert "नमस्ते!" in out and "\x1b" not in out
    log = (workspace/"storage/logs/pdive.jsonl").read_text()
    assert "नमस्ते" not in log and "key-for-unit-test" not in log + out


@pytest.mark.parametrize("status,code", [(403,"auth"),(429,"quota"),(503,"overloaded"),(400,"provider"),(200,"empty")])
def test_error_mapping_and_no_retries(status,code):
    calls = []
    def handle(request):
        calls.append(request)
        return http.Response(status,json={"error":{"code":status,"message":"private-value"}} if status!=200 else {})
    with pytest.raises(RequestError) as caught:
        Gemini(load(env={}),"dummy",transport=http.MockTransport(handle)).generate("test")
    assert len(calls) == 1 and caught.value.code == code
    assert "private-value" not in str(caught.value)


def test_rotation(workspace):
    audit = Audit(workspace,replace(load(env={}),max_bytes=4096,backups=2))
    try:
        for _ in range(180):
            audit.record("ping","ok",100)
        with pytest.raises(ValueError):
            audit.record("personal text","ok",1)
    finally:
        audit.close()
    assert len(list(workspace.glob("pdive.jsonl*"))) == 3

def test_sdk_timeout():
    def timeout(request):
        raise http.ReadTimeout("private text", request=request)
    with pytest.raises(RequestError) as caught:
        Gemini(load(env={}), "dummy", transport=http.MockTransport(timeout)).generate("hello")
    assert caught.value.code == "timeout"


def test_bad_reply_and_invalid_input(workspace, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    class Fake:
        def generate(self, text):
            assert text == "Reply with exactly OK"
            return "wrong reply"
    def factory(*args):
        return Fake()
    assert main(["ping"], root=workspace, factory=factory) == 1
    monkeypatch.setattr("builtins.input", lambda prompt: "   ")
    assert main(["ask"], root=workspace, factory=factory) == 2
    events = (workspace/"storage/logs/pdive.jsonl").read_text().splitlines()
    assert [json.loads(line)["result"] for line in events] == ["unexpected_reply", "invalid_input"]
