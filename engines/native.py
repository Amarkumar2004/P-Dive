"""Build and run our own Windows helper with the .NET Framework compiler already in Windows."""
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

from engines.vision.shell import environment

ENGINES = Path(__file__).resolve().parent
SOURCES = [ENGINES/"input"/"Control.cs", ENGINES/"diagnostics"/"Audio.cs", ENGINES/"voice"/"Voice.cs",
           ENGINES/"voice"/"Microphone.cs", ENGINES/"voice"/"Speaker.cs"]
EXE = ENGINES.parent/".runtime"/"pdive-control"/"PDiveControl.exe"
_building = threading.Lock()


def build():
    framework = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319"
    EXE.parent.mkdir(parents=True, exist_ok=True)
    wpf = [f"/r:{framework/'WPF'/name}.dll" for name in ("WindowsBase", "UIAutomationClient", "UIAutomationTypes")]
    result = subprocess.run(
        [str(framework/"csc.exe"), "/nologo", "/platform:x64", "/optimize+", f"/out:{EXE}", *wpf,
         "/r:System.Web.Extensions.dll", "/r:System.Drawing.dll", f"/r:{framework/'WPF'/'System.Speech.dll'}", *map(str, SOURCES)],
        capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW, env=environment())
    if result.returncode:
        raise RuntimeError("Helper build failed: " + result.stdout.decode("mbcs", "replace")[:2000])


def ensure():
    with _building:
        if not EXE.exists() or max(s.stat().st_mtime_ns for s in SOURCES) > EXE.stat().st_mtime_ns:
            build()


def run(command, payload=None, timeout=8):
    """Return the helper's reply. "acted" says whether input may already have been sent."""
    ensure()
    process = subprocess.Popen([str(EXE), command], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, env=environment(), creationflags=subprocess.CREATE_NO_WINDOW)
    timed_out = False
    try:
        output, _ = process.communicate(json.dumps(payload or {}).encode(), timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        output, _ = process.communicate()
        timed_out = True
    return parse(output, timed_out)


class Server:
    """One helper kept open, so a look or a step does not pay for a new process. Same replies as run()."""
    def __init__(self):
        self._lock, self._process, self._lines = threading.Lock(), None, None

    def _start(self):
        ensure()
        self._process = subprocess.Popen([str(EXE), "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, env=environment(), creationflags=subprocess.CREATE_NO_WINDOW)
        self._lines = queue.Queue()

        def read(stream, lines):
            for line in stream:
                lines.put(line)
            lines.put(None)
        threading.Thread(target=read, args=(self._process.stdout, self._lines), name="pdive-helper", daemon=True).start()

    def __call__(self, command, payload=None, timeout=8):
        with self._lock:
            if self._process is None or self._process.poll() is not None:
                self._start()
            output, limit = [], time.monotonic() + timeout
            try:
                self._process.stdin.write(f"{command} {json.dumps(payload or {})}\n".encode())
                self._process.stdin.flush()
                while True:
                    line = self._lines.get(timeout=max(.01, limit - time.monotonic()))
                    if line is None:            # it died, and may have acted before that
                        self._drop()
                        return parse(b"".join(output))
                    if line.strip() == b'{"end":true}':
                        return parse(b"".join(output))
                    output.append(line)
            except queue.Empty:
                self._drop()
                return parse(b"".join(output), True)
            except OSError:
                self._drop()
                return parse(b"".join(output))

    def _drop(self):
        process, self._process = self._process, None
        if process:
            process.kill()

    def close(self):
        with self._lock:
            self._drop()


def parse(output, timed_out=False):
    reply = {"code": "timeout" if timed_out else "error"}
    acted = False
    for line in output.decode("utf-8-sig", "replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        acted = acted or row.get("acting") is True
        if "code" in row:
            reply = row
    return {**reply, "acted": acted}
