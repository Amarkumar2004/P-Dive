"""Any other AI service, over plain HTTPS. Text and one picture in, text out. No storage, no logging, no tools."""
import base64
import io
import json
import re
import wave

import httpx2 as httpx

from core.contracts import RequestError


NOT_CHAT = re.compile(r"embed|whisper|transcri|tts|speech|audio|image|video|moderation|guard|rerank|realtime|dall|sora|ocr|parse|reward|:batch", re.I)


def _plain(schema):
    """Gemini's form of a schema as ordinary JSON Schema."""
    if isinstance(schema, dict):
        row = {k: v.lower() if k == "type" and isinstance(v, str) else _plain(v) for k, v in schema.items() if k != "property_ordering"}
        return {**row, "additionalProperties": False} if row.get("type") == "object" else row
    return [_plain(v) for v in schema] if isinstance(schema, (list, tuple)) else schema


def _json(text):
    """Only the JSON object. Some models put a fence or a sentence around it. What is in it is checked by the caller."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    return text[start:end+1] if 0 <= start < end else text


class Cloud:
    def __init__(self, about, key, model="", *, timeout=35, transport=None):
        self.about, self.model = about, model or (about.models[0] if about.models else "")
        self._key, self._timeout, self._transport, self._client = key.strip(), timeout, transport, None
        self._extras, self._sees = True, True       # what this model has turned out to accept

    def __repr__(self):
        return f"Cloud({self.about.id}, {self.model})"

    def generate(self, text):
        return self._chat("", text)

    def decide(self, rules, request, schema, picture=None):
        """One JSON reply for the acting loop. The caller validates it."""
        rules = f"{rules}\n\nThe reply is one JSON object of this form, and nothing else:\n{json.dumps(_plain(schema), separators=(',', ':'))}"
        text = json.dumps(request, ensure_ascii=False)
        if picture and self._sees:
            from engines.screen.stream import ruler
            text += ("\nThe picture shows only this window, with yellow numbers for x along the top and y down the left. Where something has "
                     "no id, read its x and y from those numbers.")
            picture = ruler(picture)
        return _json(self._chat(rules, text, picture, schema))

    def transcribe(self, pcm, languages=()):
        """Text of one spoken request: 16 kHz, 16-bit, mono. languages: what the user speaks, such as "hi". None means any."""
        if not self.about.hears:
            raise RequestError("no_ears")
        file = io.BytesIO()
        with wave.open(file, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(16000)
            out.writeframes(pcm)
        fields = {"model": self.about.hears}
        if languages and self.about.id == "openai":
            fields["languages[]"] = list(languages)
        elif len(languages) == 1:               # the others take one language or none
            fields["language"] = languages[0]
        row = self._send("POST", "/audio/transcriptions", data=fields, files={"file": ("speech.wav", file.getvalue(), "audio/wav")})
        text = row.get("text") if isinstance(row, dict) else None
        return " ".join(text.split())[:2000] if isinstance(text, str) else ""

    def models(self):
        """Check the key and return the models it may use for this work, the fitting one first."""
        if self.about.check != "/models":
            self._send("GET", self.about.check)
        row = self._send("GET", "/models")
        rows = row.get("data") if isinstance(row, dict) else row        # some services answer with the bare list
        rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)] if isinstance(rows, list) else []
        names = [r["id"] for r in rows if not NOT_CHAT.search(r["id"])]
        first = [m for m in self.about.models if m in names]
        return [*first, *sorted(n for n in names if n not in first)]

    def close(self):
        if self._client:
            self._client.close()
            self._client = None

    # What differs between the services

    def _chat(self, rules, text, picture=None, schema=None):
        """A model may refuse an extra or a picture. Then it is asked again without, and that is remembered."""
        picture = picture if self._sees else None
        tries = [(self._extras, picture)] + ([(False, picture)] if self._extras else []) + ([(self._extras, None), (False, None)] if picture else [])
        tries = list(dict.fromkeys(tries))
        for n, (extras, image) in enumerate(tries):
            try:
                answer = self._answer(self._send("POST", *self._body(rules, text, image, schema, extras)))
            except RequestError as exc:
                if exc.code != "refused" or n == len(tries) - 1:
                    raise RequestError("provider" if exc.code == "refused" else exc.code) from None
                continue
            self._extras, self._sees = extras, self._sees and (image is not None or picture is None)
            return answer

    def _body(self, rules, text, picture, schema, extras):
        image = base64.b64encode(picture).decode() if picture else ""
        if self.about.id == "anthropic":
            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image}}] if image else []
            body = {"model": self.model, "max_tokens": 16000, "messages": [{"role": "user", "content": [*content, {"type": "text", "text": text}]}]}
            if rules:                           # the same every time, so it is read from the cache
                body["system"] = [{"type": "text", "text": rules, "cache_control": {"type": "ephemeral"}}]
            if extras:
                body["output_config"] = {"effort": "low", **({"format": {"type": "json_schema", "schema": _plain(schema)}} if schema else {})}
                body["fallbacks"] = "default"
            return "/messages", body, {"anthropic-beta": "server-side-fallback-2026-07-01"} if extras else {}
        content = [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image}}] if image else text
        body = {"model": self.model, "messages": [*([{"role": "system", "content": rules}] if rules else []), {"role": "user", "content": content}]}
        if extras and schema:
            body["response_format"] = {"type": "json_object"}
        if extras and self.about.id == "openai":
            body["reasoning_effort"] = "low"
        return "/chat/completions", body, {}

    def _answer(self, row):
        try:
            if self.about.id == "anthropic":
                if row.get("stop_reason") in {"refusal", "schema_enforcement_failed"}:
                    raise RequestError("bad_reply")
                text = "".join(part["text"] for part in row["content"] if part.get("type") == "text")
            else:
                text = row["choices"][0]["message"]["content"]
                if isinstance(text, list):
                    text = "".join(part.get("text", "") for part in text if isinstance(part, dict) and part.get("type") == "text")
        except (AttributeError, KeyError, IndexError, TypeError):
            raise RequestError("provider") from None
        if not isinstance(text, str) or not text.strip():
            raise RequestError("empty")
        return text.strip()

    def _send(self, method, path, body=None, headers=None, **more):
        """One request. Redirects are not followed, so the key goes only to the address above. Errors carry a code and nothing else."""
        if not self._key and self.about.id != "custom":
            raise RequestError("missing_key")
        if self._client is None:                # kept open, or every call would start with a handshake
            self._client = httpx.Client(timeout=self._timeout, transport=self._transport, follow_redirects=False)
        own = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        if self.about.id == "anthropic":
            own = {"x-api-key": self._key, "anthropic-version": "2026-10-21"}
        try:
            reply = self._client.request(method, self.about.address + path, headers={**own, **(headers or {})}, **({"json": body} if body else {}), **more)
            code = reply.status_code
            if code == 200:
                return reply.json()
        except httpx.TimeoutException:
            raise RequestError("timeout") from None
        except (httpx.TransportError, OSError):
            self.close()                        # a dead connection must not be used again
            raise RequestError("network") from None
        except Exception:
            raise RequestError("provider") from None
        raise RequestError({400: "refused", 422: "refused", 401: "auth", 403: "auth", 402: "quota", 429: "quota", 408: "timeout", 504: "timeout"}.get(
            code, "overloaded" if code >= 500 else "provider"))
