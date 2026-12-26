"""Interfaces shared by local modules and optional cloud providers."""
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol


class TextProvider(Protocol):
    def generate(self, text: str) -> str: ...


class RequestError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


# Planning types. None of them holds pixels or raw window contents.

class Intent(StrEnum):
    LOCATE = "locate"
    ACTIVATE = "activate"
    TYPE = "type"
    MOVE_FILE = "move_file"
    OPEN_APP = "open_app"
    OPEN_PAGE = "open_page"
    UNMUTE_MIC = "unmute_mic"
    DIAGNOSE_MIC = "diagnose_mic"
    FOLLOW_SCREEN = "follow_screen"
    CANCEL = "cancel"
    UNKNOWN = "unknown"


class Risk(StrEnum):
    READ = "read"
    CHANGE = "change"
    SENSITIVE = "sensitive"


class StepStatus(StrEnum):
    PROPOSED = "proposed"
    NEEDS_APPROVAL = "needs_approval"
    SIMULATED = "simulated"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DECLINED = "declined"
    UNVERIFIED = "unverified"           # input was sent, but the result could not be confirmed
    COMPLETED = "completed"             # only the agent assigns this, after a check


@dataclass(frozen=True)
class Goal:
    text: str = field(repr=False)
    language: str                       # en, hi or hinglish
    intent: Intent
    query: frozenset[str] = field(default=frozenset(), repr=False)
    refers_back: bool = False           # "click it" with no name of its own
    negated: bool = False
    params: tuple[tuple[str, str], ...] = field(default=(), repr=False)
    missing: str = ""                   # reason code when a needed detail was not given


@dataclass(frozen=True)
class Target:
    """One control in one snapshot. The label is untrusted display data."""
    ref: str
    role: str
    label: str = field(repr=False)
    source: str
    box: tuple[int, int, int, int]
    enabled: bool | None = None
    uncertain: bool = False
    suspicious: bool = False
    editable: bool = False
    native: tuple[int, ...] = field(default=(), repr=False)     # UI Automation runtime id
    level: int | None = None            # a slider, in percent

    @property
    def center(self):
        x, y, w, h = self.box
        return x + w//2, y + h//2


@dataclass(frozen=True)
class Observation:
    frame_id: str
    captured: float                     # time.monotonic()
    bounds: tuple[int, int, int, int]
    targets: tuple[Target, ...]
    window: str | None = None           # opaque token, never a window title

    def get(self, ref):
        return next((t for t in self.targets if t.ref == ref), None)


@dataclass(frozen=True)
class Step:
    tool: str
    args: tuple[tuple[str, object], ...] = field(repr=False)
    explanation: str
    precondition: str
    expected: str
    recovery: str
    risk: Risk
    needs_approval: bool
    status: StepStatus = StepStatus.PROPOSED

    @property
    def target(self):
        return dict(self.args).get("target")


@dataclass(frozen=True)
class Plan:
    goal: Goal
    frame_id: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Decision:
    """The planner's answer: a plan, a question, a refusal or a cancellation."""
    kind: str                           # plan, clarify, refuse or cancelled
    reason: str
    language: str = "en"
    plan: Plan | None = None
    options: tuple[str, ...] = ()       # target refs the user can choose from
    notices: tuple[str, ...] = ()
    replanned: bool = False


class PlanProvider(Protocol):
    """Suggests steps. The reply is untrusted and is validated before use."""
    def propose(self, request: dict) -> object: ...
