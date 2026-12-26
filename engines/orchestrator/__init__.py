"""Planning session: observe, plan, re-check. It never acts. See agent.py for the acting loop."""
from dataclasses import replace
import threading
import time

from core.contracts import Decision, Intent, StepStatus
from engines import security
from engines.memory import Context
from engines.planner import MAX_GOAL, Planner, interpret
from engines.tools import REGISTRY
from engines.vision.observe import relocate, same_scene


class DryRun:
    """One conversation. A new goal or cancel() invalidates everything still in progress."""

    def __init__(self, observe, planner=None, *, clock=time.monotonic, max_replans=2):
        self._observe = observe
        self._planner = planner or Planner()
        self._clock = clock
        self._max_replans = max_replans
        self._lock = threading.Lock()
        self._turn = 0
        self._context = Context()
        self._reset()

    def _reset(self):
        self._goal = self._chosen = None
        self.observation = self.decision = None
        self._replans = 0

    def _publish(self, turn, goal, observation, decision, chosen=None):
        """Late results from a cancelled or replaced turn are dropped here."""
        with self._lock:
            if turn != self._turn:
                return Decision("cancelled", "cancelled", goal.language)
            self._goal, self.observation, self.decision = goal, observation, decision
            self._chosen = chosen
            if decision.plan:
                target = next((step.target for step in decision.plan.steps if step.target), None)
                if target:
                    self._context.remember(observation.get(target), observation, self._clock())
            return decision

    def look(self):
        """A new observation for checking a result. Does not touch the plan."""
        return self._observe()

    def cancel(self):
        with self._lock:
            self._turn += 1
            language = self._goal.language if self._goal else "en"
            self._reset()
            self._context.clear()
        return Decision("cancelled", "cancelled", language)

    def submit(self, text):
        """Plan a new goal. Calling again with revised words replaces the old goal."""
        if not text.strip() or len(text) > MAX_GOAL:
            return Decision("clarify", "invalid_input")
        goal = interpret(text)
        if goal.intent is Intent.CANCEL:
            return replace(self.cancel(), language=goal.language)
        with self._lock:
            self._turn += 1
            turn = self._turn
            self._reset()
            remembered = self._context.recall(self._clock()) if goal.refers_back else None
        observation = self._observe()
        again = relocate(*remembered, observation) if remembered else None
        if again and goal.intent is Intent.ACTIVATE and not goal.negated:
            # "It" names the item, but an uncertain item still needs an explicit yes.
            if security.problem(again, "activate_target") == "uncertain":
                return self._publish(turn, goal, observation,
                                     Decision("clarify", "uncertain", goal.language, options=(again.ref,)))
        chosen = again.ref if again else None
        decision = self._planner.plan(goal, observation, self._clock(), chosen=chosen)
        return self._publish(turn, goal, observation, decision, chosen)

    def choose(self, number):
        """Answer a question by option number, then re-check the item on a new snapshot."""
        with self._lock:
            goal, old, decision = self._goal, self.observation, self.decision
            if not decision or type(number) is not int or not 1 <= number <= len(decision.options):
                return Decision("clarify", "bad_choice", goal.language if goal else "en")
            target = old.get(decision.options[number-1])
            self._turn += 1
            turn = self._turn
        return self._recheck(turn, goal, old, target, picked=True)

    def refresh(self):
        """Look again. Keep the plan if its target is unchanged, otherwise plan afresh."""
        with self._lock:
            goal, old, decision, chosen = self._goal, self.observation, self.decision, self._chosen
            if not decision or not decision.plan:
                return decision or Decision("clarify", "no_target")
            ref = next((step.target for step in decision.plan.steps if step.target), None)
            target = old.get(ref) if ref else None
            self._turn += 1
            turn = self._turn
        return self._recheck(turn, goal, old, target, picked=chosen is not None)

    def _recheck(self, turn, goal, old, target, *, picked):
        new = self._observe()
        if not same_scene(old, new):
            # A same-named control in another window is a different control. Ask first.
            return self._publish(turn, goal, new, Decision("clarify", "window_changed", goal.language))
        again = relocate(target, old, new) if target else None
        if again or target is None:
            chosen = again.ref if again and picked else None
            decision = self._planner.plan(goal, new, self._clock(), chosen=chosen)
            return self._publish(turn, goal, new, decision, chosen)
        with self._lock:
            if turn != self._turn:
                return Decision("cancelled", "cancelled", goal.language)
            self._replans += 1
            exhausted = self._replans > self._max_replans
        if exhausted:
            decision = Decision("clarify", "replan_limit", goal.language)
        else:
            # The earlier choice was for something that is gone, so it does not carry over.
            decision = replace(self._planner.plan(goal, new, self._clock()), replanned=True)
        return self._publish(turn, goal, new, decision)

    def rehearse(self, simulators):
        """Walk the plan with caller-supplied fakes. Results are marked simulated, never completed."""
        with self._lock:
            turn, observation, decision, chosen = self._turn, self.observation, self.decision, self._chosen
        if not decision or not decision.plan:
            return ()
        steps = list(decision.plan.steps)
        for i, step in enumerate(steps):
            status = StepStatus.SIMULATED
            if turn != self._turn:
                status = StepStatus.CANCELLED
            elif step.needs_approval:
                status = StepStatus.NEEDS_APPROVAL
            else:
                try:
                    args = {k: v for k, v in step.args if k in REGISTRY[step.tool].args}
                    security.check(step.tool, args, observation, self._clock(),
                                   intent=decision.plan.goal.intent,
                                   candidates=frozenset({step.target} if step.target else ()),
                                   confirmed=frozenset({chosen} if chosen else ()))
                    simulators[step.tool](step)
                except Exception:
                    status = StepStatus.FAILED
                if turn != self._turn:
                    status = StepStatus.CANCELLED
            steps[i] = replace(step, status=status)
            if status is not StepStatus.SIMULATED:
                break
        return tuple(steps)
