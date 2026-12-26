"""Keys of any service, the user's own language, and listening sentence by sentence. All replies are fake, no request leaves this PC."""
import json
import threading
import time
from unittest.mock import ANY

import httpx2 as http
import pytest

import providers
from core import keystore, messages, services
from core.contracts import RequestError
from core.keystore import Saved
from engines.planner import brain, language
from engines.voice import languages
from engines.voice.turns import Turns, sentences
from providers.cloud import Cloud

KEY = "made-up-" + "0123456789" * 3
FORMS = {"gemini": "AIza" + "x" * 35, "openai": "sk-proj-" + "x" * 40, "anthropic": "sk-ant-api03-" + "x" * 40, "openrouter": "sk-or-v1-" + "a" * 64,
         "groq": "gsk_" + "x" * 50, "xai": "xai-" + "x" * 60, "nvidia": "nvapi-" + "x" * 60, "deepseek": "sk-" + "0a" * 16}


def cloud(name, *replies, model=""):
    """A client whose service answers with these (status, body) one after the other. The last one stays."""
    seen, left = [], list(replies)

    def handle(request):
        seen.append(request)
        code, body = left.pop(0) if len(left) > 1 else left[0]
        return http.Response(code, headers=body) if "location" in body else http.Response(code, json=body)
    return Cloud(services.SERVICES[name], KEY, model, transport=http.MockTransport(handle)), seen


def chat(text):
    return 200, {"choices": [{"message": {"content": text}}]}


def test_a_key_is_recognized_only_by_its_form():
    assert {name: services.detect(f" {key}\n").id for name, key in FORMS.items()} == {name: name for name in FORMS}
    assert services.detect(KEY) is None and services.detect("sk-" + "zz" * 20) is None and services.detect("") is None


@pytest.mark.parametrize("name", [n for n in services.SERVICES if n not in {"gemini", "custom"}])
def test_each_service_gets_the_key_only_in_a_header_at_its_own_address(name):
    about = services.SERVICES[name]
    reply = (200, {"stop_reason": "end_turn", "content": [{"type": "text", "text": "OK"}]}) if name == "anthropic" else chat("OK")
    client, seen = cloud(name, reply, model="m")
    assert client.generate("hello") == "OK"
    request = seen[0]
    assert str(request.url).startswith(about.address + "/") and request.url.scheme == "https" and KEY not in str(request.url)
    assert KEY not in request.content.decode() and KEY in str(request.headers.raw) and KEY not in repr(client)


def test_the_acting_loop_gets_plain_json_from_a_chat_service(monkeypatch):
    monkeypatch.setattr("engines.screen.stream.ruler", lambda picture: picture)
    client, seen = cloud("openai", chat('```json\n{"status": "done", "say": "ok"}\n```'))
    assert json.loads(client.decide(brain.RULES, {"goal": "काम"}, brain.SCHEMA, b"jpeg")) == {"status": "done", "say": "ok"}
    body = json.loads(seen[0].content)
    rules, asked = body["messages"]
    assert rules["content"].startswith(brain.RULES) and '"type":"object"' in rules["content"] and "OBJECT" not in rules["content"].split(brain.RULES)[1]
    assert "काम" in asked["content"][0]["text"] and asked["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert body["response_format"] == {"type": "json_object"} and body["model"] == "gpt-6-luna"


def test_claude_gets_a_schema_and_a_refusal_is_no_answer():
    client, seen = cloud("anthropic", (200, {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{}"}]}))
    assert client.decide("rules", {"goal": "x"}, brain.SCHEMA) == "{}"
    body = json.loads(seen[0].content)
    schema = body["output_config"]["format"]["schema"]
    assert schema["type"] == "object" and schema["additionalProperties"] is False and "property_ordering" not in json.dumps(schema)
    assert body["model"] == "claude-opus-5-6" and "temperature" not in body and "thinking" not in body
    for reason in ("refusal", "schema_enforcement_failed"):
        client, _ = cloud("anthropic", (200, {"stop_reason": reason, "content": [{"type": "text", "text": "{}"}]}))
        with pytest.raises(RequestError) as caught:
            client.decide("rules", {"goal": "x"}, brain.SCHEMA)
        assert caught.value.code == "bad_reply"


def test_a_model_without_extras_or_eyes_still_works(monkeypatch):
    monkeypatch.setattr("engines.screen.stream.ruler", lambda picture: picture)
    client, seen = cloud("groq", (400, {}), (400, {}), (400, {}), chat("{}"))
    assert client.decide("rules", {"goal": "x"}, brain.SCHEMA, b"jpeg") == "{}" and len(seen) == 4
    assert client.decide("rules", {"goal": "x"}, brain.SCHEMA, b"jpeg") == "{}" and len(seen) == 5       # remembered
    body = json.loads(seen[-1].content)
    assert "response_format" not in body and isinstance(body["messages"][1]["content"], str)


@pytest.mark.parametrize("status, code", [(401, "auth"), (403, "auth"), (402, "quota"), (429, "quota"), (500, "overloaded"), (529, "overloaded"),
                                          (404, "provider"), (400, "provider"), (302, "provider")])
def test_errors_are_codes_without_key_or_details(status, code):
    client, seen = cloud("openai", (status, {"location": "https://elsewhere.example/"} if status == 302 else {"error": f"secret {KEY}"}))
    with pytest.raises(RequestError) as caught:
        client.generate("private words")
    assert caught.value.code == code and KEY not in repr(caught.value) + str(caught.value) and caught.value.__cause__ is None
    assert {r.url.host for r in seen} == {"api.openai.com"}, "a redirect must not take the key elsewhere"


def test_models_that_can_not_do_the_work_are_left_out():
    rows = [{"id": i} for i in ("text-embedding-4", "gpt-transcribe", "zeta", "gpt-6.1-terra", "gpt-6-luna", "gpt-image-2", "x:batch")]
    client, _ = cloud("openai", (200, {"data": rows}))
    assert client.models() == ["gpt-6-luna", "gpt-6.1-terra", "zeta"]
    client, seen = cloud("openrouter", (401, {}))
    with pytest.raises(RequestError):
        client.models()
    assert seen[0].url.path.endswith("/key")            # its list of models is open to everybody


def test_speech_becomes_text_with_the_users_languages():
    client, seen = cloud("openai", (200, {"text": " गाना  चलाओ "}))
    assert client.transcribe(bytes(3200), ("hi", "en")) == "गाना चलाओ"
    sent = seen[0].read()
    assert b"RIFF" in sent and b"gpt-transcribe" in sent and sent.count(b'name="languages[]"') == 2
    with pytest.raises(RequestError) as caught:
        cloud("anthropic", (200, {}))[0].transcribe(bytes(3200))
    assert caught.value.code == "no_ears"


@pytest.mark.parametrize("text, good", [
    ("https://llm.example.com/v1/", True), ("http://localhost:11434/v1", True), ("http://127.0.0.1:1234/v1/chat/completions", True),
    ("http://llm.example.com/v1", False), ("https://user:pass@example.com", False), ("https://example.com/?a=b", False), ("https://localhost.example:x/", False),
    ("http://localhost@evil.example/", False), ("file:///C:/", False), ("https://exa mple.com", False), ("", False)])
def test_a_key_travels_only_encrypted_or_inside_this_pc(text, good):
    if good:
        assert services.address(text).endswith("/v1")
    else:
        with pytest.raises(ValueError):
            services.address(text)


def test_saved_key_is_sealed_and_the_old_file_still_works(tmp_path):
    path = tmp_path/"key.dpapi"
    (tmp_path/keystore.OLD).write_text(keystore._protect("CryptProtectData", KEY.encode("utf-16-le")).hex(), encoding="ascii")
    assert keystore.exists(path) and keystore.load(path) == Saved(KEY)
    keystore.save(KEY, path, service="groq", model="m")
    assert keystore.load(path) == Saved(KEY, "groq", "m") and [p.name for p in tmp_path.iterdir()] == ["key.dpapi"]
    assert KEY not in repr(keystore.load(path)) and KEY not in path.read_text() and KEY.encode("utf-16-le").hex() not in path.read_text().lower()
    client = providers.connect(keystore.load(path))
    assert isinstance(client, Cloud) and client.model == "m" and client.about.company == "Groq"
    with pytest.raises(ValueError):
        keystore.save("too short", path)
    keystore.save("", path, service="custom", model="m", address="http://localhost:11434/v1")
    assert providers.connect(keystore.load(path)).about.company == "a program on this PC"
    keystore.remove(path)
    assert not keystore.exists(path)
    with pytest.raises(RequestError):
        keystore.load(path)


def test_the_user_is_told_which_company_gets_the_data():
    known = [s for s in services.SERVICES.values() if s.id != "custom"]
    texts = [messages.live(s.company, s.live, s.ears) for s in known]
    assert len(set(texts)) == len(known) and all(s.company in text for s, text in zip(known, texts))
    assert "Google" not in messages.live("Groq", False, True)


@pytest.fixture
def own_language():
    yield language.speaks
    language.speaks(())


def test_yes_no_and_stop_in_other_languages(own_language):
    for yes, no in (("はい", "いいえ"), ("да", "нет"), ("ஆம்", "இல்லை"), ("نعم", "لا"), ("হ্যাঁ", "না"), ("네", "아니요"), ("ใช่", "ไม่")):
        assert language.plain_answer(yes) is True and language.plain_answer(no) is False, (yes, no)
    assert language.says_stop("стоп") and language.says_stop("止めて")
    assert language.plain_answer("ja") is not True and not language.says_stop("para")
    own_language(("de", "en"))
    assert language.plain_answer("ja") is True and language.plain_answer("nein") is False and language.says_stop("stopp")
    own_language(("es", "en"))
    assert language.plain_answer("sí") is True and language.says_stop("para") and language.plain_answer("ja") is not True
    own_language(("hi", "en"))
    assert language.plain_answer("haan") is True and language.says_stop("ruko") and not language.says_stop("para")


def test_language_hints():
    assert languages.codes("", "en-IN") == ("hi-IN", "en-IN") and languages.codes("", "en-US") == ("en-US",)
    assert languages.codes("", "de-AT") == ("de-DE", "en-US") and languages.codes("", "zh-CN")[0] == "cmn-CN" and languages.codes("", "sw-KE") == ()
    assert languages.codes("日本語 (Japanese)", "en-IN") == ("ja-JP",) and languages.short(("cmn-CN", "en-US")) == ("zh", "en")


def loud(seconds):
    return [(b"\x00\x20" * 1600)] * round(seconds*10)


def quiet(seconds):
    return [bytes(3200)] * round(seconds*10)


def test_sentences_are_cut_at_pauses_and_silence_is_never_sent():
    said = [v for k, v in sentences([*quiet(2), *loud(1), *quiet(.5), *loud(1), *quiet(3), *loud(.1), *quiet(2), *loud(.5), *quiet(1)]) if k == "said"]
    assert [round(len(pcm)/32000, 1) for pcm in said] == [3.8, 1.8]       # a pause of half a second belongs to the sentence, a click is dropped


class Mic:
    """The microphone: one second of speech for each text the service will hear."""
    def __init__(self, stop, count):
        self.told, self._stop, self._count = lambda row: None, stop, count

    def chunks(self):
        for _ in range(self._count):
            yield from [*loud(1), *quiet(1)]
        self._stop.wait(5)

    def close(self):
        pass


class Service:
    def __init__(self, *texts, meant="NO"):
        self.texts, self.meant, self.asked = list(texts), meant, []

    def transcribe(self, pcm, hints):
        text = self.texts.pop(0)
        if isinstance(text, Exception):
            raise text
        return text

    def generate(self, text):
        self.asked.append(text)
        return self.meant


def hear(service, question=None):
    count, got, stop, done = len(service.texts), [], threading.Event(), threading.Event()
    hooks = {"ready": lambda: None, "level": lambda v: None, "quiet_mic": lambda: None, "limited": lambda: got.append("limited"),
             "start": lambda text: got.append(("start", text)), "stop": lambda: got.append("stop"),
             "answer": lambda yes, words, began: got.append(("answer", yes, words, began)), "ended": lambda code: (got.append(code), done.set())}
    turns = Turns(service, stop, hooks, helper=lambda stop, mic: Mic(stop, count), asking=lambda: question, hints=("hi-IN",))
    turns.start()
    limit = time.monotonic() + 3
    while service.texts and time.monotonic() < limit:
        time.sleep(.01)
    time.sleep(.1)
    turns.close()
    assert done.wait(3)
    return got


def test_only_orders_reach_p_dive():
    service = Service("open YouTube", "dinner was great yesterday", "you", "ruko")
    assert hear(service) == [("start", "open YouTube"), "stop", "stopped"]
    assert len(service.asked) == 1 and "dinner" in service.asked[0]     # noise is not even asked about
    assert hear(Service("ミュージックを流して", meant="YES"))[0] == ("start", "ミュージックを流して")


def test_a_question_is_answered_only_by_a_plain_yes_or_no():
    before = time.monotonic()
    got = hear(Service("haan", "what a nice day", "नहीं"), question="Send it?")
    assert [row[:3] for row in got[:2]] == [("answer", True, "haan"), ("answer", False, "नहीं")] and got[2:] == ["stopped"]
    assert all(before - 60 < row[3] < time.monotonic() for row in got[:2])      # when it was said, so an old yes does not count
    assert hear(Service("YouTube kholo", "haan bhej do"), question="Send it?")[:2] == [("start", "YouTube kholo"), ("answer", True, "haan bhej do", ANY)]


def test_a_refused_key_ends_listening_and_a_limit_does_not():
    assert hear(Service(RequestError("auth"))) == ["auth"]
    assert hear(Service(RequestError("quota"), "open Notepad")) == ["limited", ("start", "open Notepad"), "stopped"]
