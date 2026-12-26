"""Strict startup settings. Keys never belong in a config file."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[1]


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    model: str
    timeout_seconds: int
    max_bytes: int
    backups: int
    live_model: str = "gemini-4-live"


def load(path=ROOT / "config" / "pdive.toml", env=None):
    env = os.environ if env is None else env
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
        provider, logs = data["gemini"], data["logging"]
        if (set(data) != {"gemini", "logging"} or not {"model", "timeout_seconds"} <= set(provider) <= {"model", "timeout_seconds", "live_model"}
                or set(logs) != {"max_bytes", "backups"}):
            raise ConfigError("Unexpected or missing config field.")
        settings = Settings(env.get("GEMINI_MODEL", provider["model"]),
                            provider["timeout_seconds"], logs["max_bytes"], logs["backups"],
                            provider.get("live_model", "gemini-4-live"))
    except (OSError, KeyError, TypeError, tomllib.TOMLDecodeError, UnicodeError):
        raise ConfigError("Cannot read config/pdive.toml. Check its format.") from None
    for name in (settings.model, settings.live_model):
        if not isinstance(name, str) or not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]{0,95}", name):
            raise ConfigError("Invalid Gemini model name.")
    for value, low, high in [(settings.timeout_seconds, 1, 120),
                             (settings.max_bytes, 4096, 10485760), (settings.backups, 1, 10)]:
        if type(value) is not int or not low <= value <= high:
            raise ConfigError("Invalid timeout or log rotation setting.")
    return settings
