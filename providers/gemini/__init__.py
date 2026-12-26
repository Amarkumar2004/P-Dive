"""Gemini connector. Text in, text out. No tools, automatic retries or conversation storage."""
import io
import json
import wave

import httpx2 as httpx
from core.contracts import RequestError
from core.services import GEMINI


ADDRESS = "https://generativelanguage.googleapis.com/"


class Gemini:
    about = GEMINI
    spoken = "Hindi, Hinglish or English"       # or another language of the user, for the ears

    def __init__(self, settings, key, *, transport=None):
        self.settings = settings
        self._key = key.strip()
        self._transport = transport
        self._clients = {}

    def generate(self, text):
        return self._call("v1", text)

    def decide(self, rules, request, schema, picture=None):
        """One JSON reply for the acting loop. The caller validates it."""
        from google.genai import types
        parts = [types.Part.from_text(text=json.dumps(request, ensure_ascii=False))]
        if picture:
            parts.append(types.Part.from_bytes(data=picture, mime_type="image/jpeg"))
        return self._call("v1beta", types.Content(role="user", parts=parts), {
            "system_instruction": rules, "response_mime_type": "application/json",
            "response_schema": schema, "temperature": 0})

    def __repr__(self):
        return f"Gemini({self.settings.model})"

    def models(self):
        """Check the key, and nothing else. The model comes from the settings file."""
        if not self._key:
            raise RequestError("missing_key")
        try:
            with httpx.Client(timeout=self.settings.timeout_seconds, transport=self._transport, follow_redirects=False) as client:
                code = client.get(ADDRESS + "v1beta/models", params={"pageSize": 1}, headers={"x-goog-api-key": self._key}).status_code
        except httpx.TimeoutException:
            raise RequestError("timeout") from None
        except (httpx.TransportError, OSError):
            raise RequestError("network") from None
        if code != 200:                         # a wrong key is a 400 here
            raise RequestError({400: "auth", 401: "auth", 403: "auth", 429: "quota"}.get(code, "overloaded" if code >= 500 else "provider"))
        return [self.settings.model]

    def transcribe(self, pcm, languages=()):
        """Text of one spoken request: 16 kHz, 16-bit, mono. languages is for other services, see spoken."""
        return self._listen(pcm, f"Write down exactly what is said. The speaker uses {self.spoken}, and gives commands "
                                 "to a PC assistant. Keep app names in English letters. Reply with the words only, or with [] if "
                                 "there is no speech.")

    def rest(self, pcm, known):
        """The words of a later part of a request, unless they are among the words that are known already."""
        return self._listen(pcm, f"This is a part of what somebody said to a PC assistant in {self.spoken}. Write down exactly "
                                 "what is said in it, in the usual script of that language, Hindi never in Urdu script. These words are known already: "
                                 f"{json.dumps(known, ensure_ascii=False)}. If they already contain what is said here, also in another "
                                 "script or spelling, or if there is no speech, reply with [] only. Otherwise reply with the words only.")

    def _listen(self, pcm, ask):
        from google.genai import types
        file = io.BytesIO()
        with wave.open(file, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(16000)
            out.writeframes(pcm)
        text = self._call("v1beta", types.Content(role="user", parts=[
            types.Part.from_bytes(data=file.getvalue(), mime_type="audio/wav"),
            types.Part.from_text(text=ask)]), {"temperature": 0})
        text = " ".join(text.split())
        return "" if text in {"[]", "[ ]"} else text[:2000]

    def live(self, config):
        """Open a two-way voice session. The caller runs it on its own event loop."""
        if not self._key:
            raise RequestError("missing_key")
        from google import genai
        client = genai.Client(api_key=self._key, vertexai=False, http_options={"api_version": "v1beta"})
        return client.aio.live.connect(model=self.settings.live_model, config=config)

    def _call(self, version, text, config=None):
        if not self._key:
            raise RequestError("missing_key")
        from google import genai
        from google.genai import errors, types

        if (client := self._clients.get(version)) is None:      # kept open, or every call would start with a handshake
            client = self._clients[version] = genai.Client(api_key=self._key, vertexai=False, http_options=types.HttpOptions(
                api_version=version, base_url=ADDRESS,
                timeout=self.settings.timeout_seconds * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),
                client_args={"transport": self._transport} if self._transport else {}))
        try:
            response = client.models.generate_content(model=self.settings.model, contents=text, config=config)
            answer = (response.text or "").strip()
        except errors.APIError as exc:
            code = {401:"auth", 403:"auth", 429:"quota", 408:"timeout", 504:"timeout",
                    500:"overloaded", 502:"overloaded", 503:"overloaded"}.get(exc.code, "provider")
            raise RequestError(code) from None
        except (httpx.TimeoutException, TimeoutError):
            raise RequestError("timeout") from None
        except (httpx.TransportError, OSError):
            self._clients.pop(version, None)    # a dead connection must not be used again
            raise RequestError("network") from None
        except Exception:
            raise RequestError("provider") from None
        if not answer:
            raise RequestError("empty")
        return answer

