"""The AI services P-Dive knows, and whose key a key is. Nothing here opens a connection."""
from dataclasses import dataclass
import re
from urllib.parse import urlsplit

from core.contracts import RequestError


@dataclass(frozen=True)
class Service:
    """models: the first one that the key may use is taken. hears: its model for speech, if it has one."""
    id: str
    name: str
    company: str                        # who gets the data. Shown when the user is asked
    address: str = ""
    models: tuple[str, ...] = ()
    hears: str = ""
    key: str = ""                       # what its keys look like. Empty: they can not be told from others
    live: bool = False                  # can it watch and listen all the time
    check: str = "/models"              # answers only with a good key

    @property
    def ears(self):
        return self.live or bool(self.hears)


SERVICES = {s.id: s for s in (
    Service("gemini", "Google Gemini", "Google", key=r"AIza[\w-]{30,}|AQ\.[\w.-]{20,}", live=True),
    Service("openai", "OpenAI", "OpenAI", "https://api.openai.com/v1", ("gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol"), "gpt-transcribe",
            r"sk-(proj|svcacct|admin)-[\w-]{20,}|sk-\w*T3BlbkFJ\w*"),
    Service("anthropic", "Anthropic Claude", "Anthropic", "https://api.anthropic.com/v1", ("claude-opus-5-6",), key=r"sk-ant-[\w-]{20,}"),
    Service("openrouter", "OpenRouter", "OpenRouter and the maker of the chosen model", "https://openrouter.ai/api/v1",
            ("google/gemini-3.5-flash-lite", "openrouter/auto"), key=r"sk-or-[\w-]{20,}", check="/key"),
    Service("groq", "Groq", "Groq", "https://api.groq.com/openai/v1", ("qwen/qwen3.8-27b", "openai/gpt-oss-120b"), "whisper-large-v3-turbo", r"gsk_\w{20,}"),
    Service("xai", "xAI Grok", "xAI", "https://api.x.ai/v1", ("grok-4.20-0309-non-reasoning", "grok-4.7"), key=r"xai-[\w-]{20,}"),
    Service("deepseek", "DeepSeek", "DeepSeek", "https://api.deepseek.com", ("deepseek-flash",), key=r"sk-[0-9a-f]{32}"),
    Service("mistral", "Mistral", "Mistral", "https://api.mistral.ai/v1", ("mistral-small-latest",), "voxtral-mini-latest"),
    Service("nvidia", "NVIDIA", "NVIDIA", "https://integrate.api.nvidia.com/v1", key=r"nvapi-[\w-]{20,}"),
    Service("cerebras", "Cerebras", "Cerebras", "https://api.cerebras.ai/v1", key=r"csk-\w{20,}"),
    Service("together", "Together AI", "Together AI", "https://api.together.xyz/v1"),
    Service("fireworks", "Fireworks AI", "Fireworks AI", "https://api.fireworks.ai/inference/v1", key=r"fw_\w{16,}"),
    Service("custom", "Other (OpenAI-compatible)", ""))}
GEMINI = SERVICES["gemini"]
HERE = {"localhost", "127.0.0.1", "::1"}


def detect(key):
    """Whose key is this, by its form only. None if that is not certain: a key is never tried at one service after the other,
    because that would show it to companies it does not belong to."""
    return next((s for s in SERVICES.values() if s.key and re.fullmatch(s.key, key.strip())), None)


def address(text):
    """A checked base address. The key travels to it, so it must be encrypted, or on this PC."""
    text = text.strip().rstrip("/").removesuffix("/chat/completions")
    try:
        parts = urlsplit(text)
        host, _ = parts.hostname, parts.port        # raises if the port is no number
    except ValueError:
        raise ValueError("not an address") from None
    if (not host or parts.username or parts.password or parts.query or parts.fragment or re.search(r"[\s\\]", text)
            or parts.scheme not in ({"https", "http"} if host in HERE else {"https"})):
        raise ValueError("not an address")
    return text


def service(name, where=""):
    """The service with this id. For an address of the user's own, that host is who gets the data."""
    found = SERVICES.get(name)
    if found is None:
        raise RequestError("provider")
    if found.id != "custom":
        return found
    try:
        base = address(where)
    except ValueError:
        raise RequestError("provider") from None
    host = urlsplit(base).hostname
    return Service("custom", host, "a program on this PC" if host in HERE else host, base)
