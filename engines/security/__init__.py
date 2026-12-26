"""Checks for proposed actions. Provider output is untrusted input."""
import re

from core.contracts import Risk
from engines.tools import ALLOWED, REGISTRY, make_step

MAX_AGE = 10.0      # seconds. Phase 4 needs a much tighter check right before input.
MAX_STEPS = 8
SENSITIVE = re.compile(
    r"\b(delete|remove|erase|format|reset|install|uninstall|send|submit|share|upload|pay|buy|purchase"
    r"|confirm|close|exit|quit|sign out|log ?out|shut ?down|restart)\b"
    r"|हटा|मिटा|डिलीट|इंस्टॉल|भेज|भुगतान|ख\u093c?रीद", re.I)


class PolicyError(ValueError):
    """Holds a fixed reason code. Never the rejected content."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def fresh(observation, now):
    return 0 <= now - observation.captured <= MAX_AGE


def problem(target, tool, confirmed=frozenset()):
    """Why this tool cannot use this target yet, or None."""
    if REGISTRY[tool].risk is Risk.READ:
        return None
    if target.suspicious:
        return "untrusted_label"
    if target.enabled is False:
        return "disabled"
    if tool == "type_text" and not target.editable:
        return "not_editable"
    if target.role == "Text":
        return "not_control"
    if target.uncertain and target.ref not in confirmed:
        return "uncertain"
    return None


def check(name, args, observation, now, *, intent, candidates, confirmed=frozenset()):
    """Raise PolicyError unless this exact call may be proposed for this goal."""
    if type(name) is not str or name not in REGISTRY:
        raise PolicyError("unknown_tool")
    if name not in ALLOWED.get(intent, ()):
        raise PolicyError("tool_not_allowed")
    if type(args) is not dict or set(args) != set(REGISTRY[name].args):
        raise PolicyError("bad_arguments")
    if not fresh(observation, now):
        raise PolicyError("stale")
    if "target" not in args:
        return None
    if type(args["target"]) is not str or args["target"] not in candidates:
        raise PolicyError("bad_arguments")
    target = observation.get(args["target"])
    if target is None:
        raise PolicyError("stale")
    reason = problem(target, name, confirmed)
    if reason:
        raise PolicyError(reason)
    return target


def validate(raw, observation, now, *, language, params=(), **scope):
    """Convert a provider reply into steps, or reject all of it."""
    params = dict(params)
    if type(raw) is not dict or set(raw) != {"steps"} or type(raw["steps"]) is not list:
        raise PolicyError("malformed")
    if not 1 <= len(raw["steps"]) <= MAX_STEPS:
        raise PolicyError("malformed")
    steps = []
    for item in raw["steps"]:
        if type(item) is not dict or set(item) != {"tool", "args"}:
            raise PolicyError("malformed")
        target = check(item["tool"], item["args"], observation, now, **scope)
        args = {**item["args"], **{name: params[name] for name in REGISTRY[item["tool"]].bound}}
        risky = item["tool"] == "activate_target" and SENSITIVE.search(target.label)
        steps.append(make_step(item["tool"], args, language, Risk.SENSITIVE if risky else None))
    if sum(step.risk is not Risk.READ for step in steps) > 1:
        raise PolicyError("too_many_changes")
    return tuple(steps)
