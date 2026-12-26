"""The acting loop: check, ask, look again, act once, verify. Works on one plan at a time."""
from dataclasses import dataclass, field, replace
import time

from core.contracts import Decision, Step, StepStatus
from engines.input import ObserveError
from engines.recovery import may_retry
from engines.verifier import responded

HALTED = {"stopped", "takeover"}


@dataclass(frozen=True)
class Report:
    code: str                               # done, unverified, declined, stopped, timeout, question or a failure code
    steps: tuple[Step, ...]
    question: Decision | None = None        # the screen changed, so the user must decide again
    facts: dict = field(default_factory=dict, repr=False)


class Agent:
    """execute(step, observation) -> Outcome. approve(step, observation) -> bool, and it may block."""
    def __init__(self, session, execute, approve, stop, *, clock=time.monotonic, max_seconds=60.0):
        self._session, self._execute, self._approve, self._stop = session, execute, approve, stop
        self._clock, self._max_seconds = clock, max_seconds

    def run(self, decision):
        steps, facts = list(decision.plan.steps), {}
        started, waited = self._clock(), 0.0

        def finish(index, status, code, question=None):
            steps[index] = replace(steps[index], status=status)
            return Report(code, tuple(steps), question, facts)

        code = "done"
        for index, step in enumerate(steps):
            if self._stop.is_set():
                return finish(index, StepStatus.CANCELLED, "stopped")
            if self._clock() - started - waited > self._max_seconds:
                return finish(index, StepStatus.CANCELLED, "timeout")
            if step.needs_approval:
                asked = self._clock()
                approved = self._approve(step, self._session.observation)
                waited += self._clock() - asked
                if self._stop.is_set():
                    return finish(index, StepStatus.CANCELLED, "stopped")
                if approved is not True:
                    return finish(index, StepStatus.DECLINED, "declined")
            attempt = 0
            while True:
                if step.target:
                    # The approval covers this exact control. Any change needs a new answer.
                    try:
                        fresh = self._session.refresh()
                    except ObserveError as exc:
                        return finish(index, StepStatus.FAILED, exc.code)
                    if fresh.kind == "cancelled":
                        return finish(index, StepStatus.CANCELLED, "stopped")
                    if not fresh.plan or fresh.replanned:
                        return finish(index, StepStatus.PROPOSED, "question", fresh)
                    # Refs belong to one look at the screen, so the later steps need the new ones too.
                    steps[index:] = fresh.plan.steps[index:]
                    step = steps[index]
                view = self._session.observation
                if view is None:
                    return finish(index, StepStatus.CANCELLED, "stopped")
                outcome = self._execute(step, view)
                if not may_retry(outcome, attempt):
                    break
                attempt += 1
                if self._stop.wait(.3):
                    return finish(index, StepStatus.CANCELLED, "stopped")
            facts.update(outcome.facts)
            if outcome.code in HALTED:
                return finish(index, StepStatus.CANCELLED, "partial" if outcome.acted else outcome.code)
            if not outcome.done:
                if outcome.acted:
                    return finish(index, StepStatus.UNVERIFIED, "partial")
                return finish(index, StepStatus.FAILED, outcome.code)
            verified = outcome.verified
            if verified is None:
                verified = self._check(view)
            if not verified:
                return finish(index, StepStatus.UNVERIFIED, "unverified")
            steps[index] = replace(step, status=StepStatus.COMPLETED)
        return Report(code, tuple(steps), None, facts)

    def _check(self, before):
        """Did anything visible change? The window closing also counts."""
        for pause in (.3, .7, 1.0):
            self._stop.wait(pause)
            try:
                if responded(before, self._session.look()):
                    return True
            except ObserveError as exc:
                return exc.code == "window_gone"
            if self._stop.is_set():
                break
        return False
