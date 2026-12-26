"""Offline planning. Produces proposals and questions, never an action."""
from core.contracts import Decision, Intent, Plan, Risk
from engines import security
from engines.planner.language import interpret, match
from engines.tools import ALLOWED

MAX_GOAL = 2000
RECIPES = {
    Intent.LOCATE: ("identify_target",),
    Intent.ACTIVATE: ("identify_target", "activate_target"),
    Intent.TYPE: ("type_text",),
    Intent.DIAGNOSE_MIC: ("list_input_devices", "read_default_input", "read_mic_privacy"),
    Intent.UNMUTE_MIC: ("unmute_microphone",),
    Intent.MOVE_FILE: ("move_file",),
    Intent.OPEN_APP: ("open_app",),
    Intent.OPEN_PAGE: ("open_page",),
}
ON_SCREEN = {Intent.LOCATE, Intent.ACTIVATE, Intent.TYPE}


class RulesProvider:
    """The default local provider. Fixed recipes, no model."""
    def propose(self, request):
        args = {"target": request["targets"][0]["ref"]} if request["targets"] else {}
        return {"steps": [{"tool": name, "args": args} for name in RECIPES[request["intent"]]]}


class Planner:
    def __init__(self, provider=None):
        self.provider = provider or RulesProvider()

    def plan(self, goal, observation, now, *, chosen=None):
        """chosen is a ref in this snapshot that the user explicitly picked."""
        def answer(kind, reason, **kw):
            return Decision(kind, reason, goal.language, notices=tuple(notices), **kw)

        notices = ["screen_instructions"] if any(t.suspicious for t in observation.targets) else []
        if goal.intent is Intent.CANCEL:
            return answer("cancelled", "cancelled")
        if goal.intent is Intent.FOLLOW_SCREEN:
            return answer("refuse", "follow_screen")
        if goal.intent is Intent.UNKNOWN:
            return answer("clarify", "unsupported")
        if goal.negated:
            return answer("clarify", "negated")
        if goal.missing:
            return answer("clarify", goal.missing)
        if not security.fresh(observation, now):
            return answer("clarify", "stale")

        targets, confirmed = (), frozenset()
        if goal.intent in ON_SCREEN:
            tool = RECIPES[goal.intent][-1]
            if chosen is not None:
                target = observation.get(chosen)
                targets = (target,) if target else ()
            elif goal.intent is Intent.TYPE:
                fields = [t for t in observation.targets if t.editable]
                targets = match(goal.query, fields) if goal.query else fields
            else:
                targets = match(goal.query, observation.targets)
                # A button often contains a text element with the same name. Prefer the control.
                targets = [t for t in targets if t.role != "Text"] or targets
            if not targets:
                return answer("clarify", "not_found" if goal.query else
                              "no_field" if goal.intent is Intent.TYPE else "no_target")
            if len(targets) > 1:
                return answer("clarify", "ambiguous", options=tuple(t.ref for t in targets))
            target = targets[0]
            confirmed = frozenset({chosen} if chosen else ())
            reason = security.problem(target, tool, confirmed)
            if reason:
                kind = "refuse" if reason == "untrusted_label" else "clarify"
                return answer(kind, reason, options=(target.ref,) if reason == "uncertain" else ())
            if target.uncertain:
                notices.append("uncertain_target")
            if target.enabled is False:
                notices.append("disabled_target")

        # No goal text, label, title or image here: this provider only picks tools. brain.py has its own request.
        request = {
            "intent": str(goal.intent), "language": goal.language,
            "tools": sorted(ALLOWED[goal.intent]),
            "targets": [{"ref": t.ref, "role": t.role, "enabled": t.enabled, "uncertain": t.uncertain}
                        for t in targets],
        }
        try:
            steps = security.validate(
                self.provider.propose(request), observation, now, language=goal.language, params=goal.params,
                intent=goal.intent, candidates=frozenset(t.ref for t in targets), confirmed=confirmed)
        except Exception:
            # Fail closed, and never surface provider text.
            return answer("refuse", "invalid_plan")
        if any(step.risk is Risk.SENSITIVE for step in steps):
            notices.append("sensitive_target")
        return answer("plan", "ok", plan=Plan(goal, observation.frame_id, steps))


__all__ = ["MAX_GOAL", "Planner", "RulesProvider", "interpret", "match"]
