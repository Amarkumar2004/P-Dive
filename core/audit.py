"""Log bounded metadata only, without provider payloads or exception text."""
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler


class Audit:
    def __init__(self, directory, settings):
        directory.mkdir(exist_ok=True, parents=True)
        self.handler = RotatingFileHandler(directory / "pdive.jsonl", encoding="utf-8",
                                           maxBytes=settings.max_bytes, backupCount=settings.backups)

    def record(self, operation, outcome, elapsed_ms, spent=None):
        """spent: how much of the time went where. Only numbers under these names."""
        if operation not in {"doctor", "ping", "ask", "plan", "plan-demo", "app", "act"} or outcome not in {
                "ok", "missing_key", "auth", "quota", "timeout", "network", "provider", "overloaded", "stuck",
                "empty", "invalid_input", "unexpected_reply", "cancelled", "internal",
                "done", "unverified", "partial", "declined", "stopped", "question", "failed", "bad_reply", "step_limit"}:
            raise ValueError("Unknown audit code")
        event = dict(time=datetime.now(timezone.utc).isoformat(), operation=operation,
                     result=outcome, elapsed_ms=int(elapsed_ms))
        event.update({k: int(spent[k]) for k in ("model_ms", "asked_ms", "look_ms", "calls", "steps") if spent and k in spent})
        self.handler.handle(logging.LogRecord("pdive", logging.INFO, "", 0, json.dumps(event), (), None))

    def close(self):
        self.handler.close()
