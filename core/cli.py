"""Composition root for P-Dive. Local vision and planning have no access to a cloud provider."""
import argparse
from importlib.metadata import version
import os
import re
import sys
from time import perf_counter

from core import __version__
from core.audit import Audit
from core.contracts import RequestError
from core.settings import ROOT, ConfigError, load
from engines.reasoning import TextEngine


MESSAGES = {
    "missing_key": "Gemini key missing. Run Set-Gemini-Key.cmd first.",
    "auth": "Access denied. Check key and project permissions.",
    "quota": "Gemini quota or rate limit reached. No retry was made.",
    "timeout": "Gemini timed out.",
    "network": "Cannot reach Gemini. Check the internet connection.",
    "overloaded": "Gemini is overloaded right now. Try again in a minute.",
    "provider": "Gemini request failed. Check model access and configuration.",
    "empty": "No text returned.",
    "invalid_input": "Enter 1 to 8000 characters.",
    "unexpected_reply": "Gemini responded, but the reply did not match OK.",
    "cancelled": "Cancelled.",
    "internal": "P-Dive could not finish this operation.",
}


def main(argv=None, *, root=ROOT, factory=None):
    parser = argparse.ArgumentParser(prog="P-Dive")
    parser.add_argument("command", choices=["doctor", "ping", "ask", "vision", "sample", "plan", "plan-demo", "app", "app-check"],
                        default="doctor", nargs="?")
    args = parser.parse_args(argv)
    if args.command in {"vision", "sample"}:
        from desktop.vision import run, check_sample
        return run() if args.command == "vision" else check_sample()
    try:
        settings = load(root / "config" / "pdive.toml")
        audit = Audit(root / "storage" / "logs", settings)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 2
    except OSError:
        print("Cannot open P-Dive logs under storage.", file=sys.stderr)
        return 2

    local = args.command in {"plan", "plan-demo", "app", "app-check"}
    key = "" if local else (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    status = "ok"
    started = perf_counter()
    try:
        if args.command == "doctor":
            print(f"P-Dive {__version__}  |  Offline check")
            print(f"Python {sys.version.split()[0]}  |  Gemini SDK {version('google-genai')}")
            print(f"Model: {settings.model}  |  Timeout: {settings.timeout_seconds}s")
            print("Config and log directory: ready")
            print("Local vision: ready  |  Screen and microphone: off until you start them")
            print("Assistant: offline. Actions are off until you allow them, then it asks each time")
            print("Key: available (not tested)" if key else "Key: absent. Run Set-Gemini-Key.cmd for cloud access.")
        elif local:
            if args.command.startswith("app"):
                from desktop.app import run
                failed = run(lambda code, ms, spent=None: audit.record("act", code, ms, spent), check=args.command == "app-check")
            else:
                from core.plan import demo, run
                failed = (run if args.command == "plan" else demo)()
            if failed:
                status = "internal"
        else:
            if not key:
                raise RequestError("missing_key")
            if factory is None:
                from providers.gemini import Gemini
                factory = Gemini
            engine = TextEngine(factory(settings, key))
            if args.command == "ping":
                print(engine.ping())
            else:
                message = input("Text to send to Gemini > ")
                started = perf_counter()
                answer = engine.ask(message)
                print(re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", answer))
    except RequestError as exc:
        status = exc.code if exc.code in MESSAGES else "internal"
    except (KeyboardInterrupt, EOFError):
        status = "cancelled"
    except Exception:
        status = "internal"
    finally:
        elapsed = round((perf_counter() - started) * 1000)
        audit.record("app" if args.command == "app-check" else args.command, status, elapsed)
        audit.close()
    if status != "ok":
        print(MESSAGES[status], file=sys.stderr)
        return 2 if status in {"missing_key", "invalid_input"} else 1
    if args.command in {"ping", "ask"}:
        print(f"Elapsed: {elapsed} ms")
    return 0
