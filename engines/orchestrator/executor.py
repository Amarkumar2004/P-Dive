"""Run one approved step. Each registered tool has exactly one handler here."""
from dataclasses import dataclass, field

from engines import diagnostics
from engines.files import FileError
from engines.input import ObserveError


@dataclass(frozen=True)
class Outcome:
    """acted: input may have reached Windows. verified: True, False, or None if nobody checked yet."""
    code: str
    acted: bool = False
    verified: bool | None = None
    facts: dict = field(default_factory=dict, repr=False)

    @property
    def done(self):
        return self.code == "done"


class Executor:
    def __init__(self, desktop, stop, armed, *, window, show, sandbox, launch, browse, privacy=diagnostics.privacy):
        self._desktop, self._stop, self._armed = desktop, stop, armed
        self._window, self._show, self._sandbox = window, show, sandbox
        self._launch, self._browse, self._privacy = launch, browse, privacy
        self._handlers = {
            "identify_target": self._identify, "activate_target": self._send, "type_text": self._send,
            "list_input_devices": self._devices, "read_default_input": self._devices,
            "read_mic_privacy": self._read_privacy, "unmute_microphone": self._unmute,
            "move_file": self._move, "open_app": self._open_app, "open_page": self._open_page}

    def __call__(self, step, observation):
        if step.needs_approval and not self._armed():
            return Outcome("no_stop")       # no input without a working stop key
        if self._stop.is_set():
            return Outcome("stopped")
        args = dict(step.args)
        target = observation.get(args["target"]) if "target" in args else None
        try:
            return self._handlers[step.tool](target, args)
        except (FileError, ObserveError) as exc:
            return Outcome(exc.code)

    def _identify(self, target, args):
        self._show(target.box)
        return Outcome("done", verified=True)

    def _devices(self, target, args):
        reply = self._desktop.audio()
        if reply["code"] != "ok":
            return Outcome("unavailable")
        return Outcome("done", verified=True, facts={"devices": reply["devices"]})

    def _read_privacy(self, target, args):
        return Outcome("done", verified=True, facts={"allowed": self._privacy()})

    def _send(self, target, args):
        window = self._window()
        self._show(None)                    # the highlight must not sit over the target
        self._desktop.focus(window)
        return self._reply(self._desktop.act(window, target, self._stop, args.get("text")))

    def _unmute(self, target, args):
        return self._reply(self._desktop.unmute(self._stop))

    def _move(self, target, args):
        return Outcome("done", acted=True, verified=self._sandbox.move(args["file"], args["folder"]))

    def _open_app(self, target, args):
        return self._open(lambda: self._launch(args["app"]))

    def _open_page(self, target, args):
        return self._open(lambda: self._browse(args["file"], self._sandbox))

    def _open(self, start):
        before = {w.token: w.title for w in self._desktop.windows()}
        try:
            start()
        except OSError:
            return Outcome("unavailable")
        for _ in range(12):
            if self._stop.wait(.4):
                break
            # An app may reuse its window, so a new title counts as well as a new window.
            if any(before.get(w.token) != w.title for w in self._desktop.windows()):
                return Outcome("done", acted=True, verified=True)
        return Outcome("done", acted=True, verified=False)

    @staticmethod
    def _reply(reply):
        return Outcome(reply["code"], reply["acted"], reply.get("verified"))
