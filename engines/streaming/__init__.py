"""A bounded, local capture and analysis session. Stop invalidates pending work."""
import threading
import time
import numpy as np
from engines.screen import capture, monitors, sample
from engines.ocr import Reader
from engines.vision import Analysis, analyze, shell


class Session:
    def __init__(self, region=None, *, source_factory=None, reader_factory=Reader):
        self.region = region
        self.source_factory = source_factory
        self.use_shell = region is not None and source_factory is None
        self.reader_factory = reader_factory
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._fresh = threading.Event()
        self._frame = self._analysis = self._mask = None
        self._error = None
        self._fps = 0
        self.threads = []

    def start(self, mask=None):
        if self.threads or self._cancel.is_set():
            raise RuntimeError("Session is single-use")
        self.set_mask(mask)
        self.threads = [threading.Thread(target=target, daemon=True)
                        for target in (self._capture, self._analyze)]
        for thread in self.threads:
            thread.start()

    def set_mask(self, mask):
        with self._lock:
            self._mask = mask

    def snapshot(self):
        with self._lock:
            return self._frame, self._analysis, self._fps, self._error

    def stop(self, error=None):
        with self._lock:
            self._cancel.set()
            self._frame = self._analysis = None
            self._fps = 0
            self._error = self._error or error
        self._fresh.set()

    def _publish(self, frame, fps):
        with self._lock:
            if not self._cancel.is_set():
                self._frame, self._fps = frame, fps
                self._fresh.set()

    def _capture(self):
        try:
            if self.region is None:
                self._publish(sample(), 0)
                return
            factory = self.source_factory
            if factory is None:
                from mss import MSS
                factory = MSS
            with factory() as source:
                if self.region not in monitors(source):
                    self.stop("Display changed. Refresh displays and select again.")
                    return
                count, tick, fps = 0, time.monotonic(), 0
                while not self._cancel.is_set():
                    start = time.monotonic()
                    with self._lock:
                        mask = self._mask
                    frame = capture(source, self.region, mask)
                    count += 1
                    if start-tick >= 1:
                        fps, count, tick = round(count/(start-tick),1), 0, start
                    self._publish(frame, fps)
                    self._cancel.wait(max(0, .1-(time.monotonic()-start)))
        except Exception:
            self.stop("Capture stopped. Check the selected display.")

    def _analyze(self):
        try:
            self._fresh.wait()
            if self._cancel.is_set():
                return
            reader = self.reader_factory()
            while not self._cancel.is_set():
                self._fresh.wait()
                self._fresh.clear()
                frame, previous, _, _ = self.snapshot()
                if frame is None or self._cancel.is_set():
                    return
                if previous is not None and np.array_equal(frame.pixels, previous.frame.pixels):
                    continue
                native, status = (), "OCR"
                if self.use_shell:
                    try:
                        payload = shell.read(frame.bounds)
                        with self._lock:
                            latest, mask = self._frame, self._mask
                        if latest is None or self._cancel.is_set():
                            return
                        candidates = shell.decode(payload, frame.bounds, mask)
                        unchanged = {e for e in candidates if shell.stable(e, frame, latest)}
                        # Active taskbar buttons can animate even without a role change.
                        # Only accept a changing button if the OS reports its identical name and box twice.
                        changed = {e for e in candidates if e.kind == "App" and e not in unchanged}
                        if changed and not self._cancel.is_set():
                            repeat = shell.read(frame.bounds)
                            unchanged.update(changed.intersection(shell.decode(repeat, frame.bounds, mask)))
                        native = tuple(e for e in candidates if e in unchanged)
                        status = "Windows + OCR" if not payload["skipped"] else "Partial Windows + OCR"
                        if native:
                            brief = shell.merge(Analysis(frame,(),0),native,"Windows / OCR pending")
                            with self._lock:
                                if self._cancel.is_set():
                                    return
                                self._analysis = brief
                    except Exception:
                        status = "OCR only / shell unavailable"
                if self._cancel.is_set():
                    return
                result = analyze(frame, reader)
                if self.use_shell:
                    result = shell.merge(result, native, status)
                with self._lock:
                    if self._cancel.is_set():
                        return
                    self._analysis = result
                if self.region is None:
                    return
                self._cancel.wait(.25)
        except Exception:
            self.stop("Local analysis failed. Check the OCR runtime.")
