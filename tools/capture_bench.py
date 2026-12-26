"""Measure primary monitor capture locally. Never store or transmit pixels."""
import json
from statistics import median, quantiles
from time import perf_counter
from mss import MSS

def measure(sct, monitor, count=60):
    times = []
    for i in range(count + 5):
        start = perf_counter()
        frame = sct.grab(monitor)
        elapsed = perf_counter() - start
        if frame.size != (monitor["width"], monitor["height"]):
            raise RuntimeError("Unexpected frame dimensions")
        if i >= 5:
            times.append(elapsed * 1000)
    return dict(width=monitor["width"], height=monitor["height"], samples=count,
                median_ms=round(median(times), 2),
                p95_ms=round(quantiles(times, n=100, method="inclusive")[94], 2),
                capture_fps=round(count * 1000 / sum(times), 2))

if __name__ == "__main__":
    with MSS() as screen:
        primary = next((m for m in screen.monitors[1:] if m["left"] == m["top"] == 0), screen.monitors[1])
        crop = dict(primary, width=min(primary["width"],640), height=min(primary["height"],360))
        print(json.dumps(dict(monitors=len(screen.monitors)-1, primary=measure(screen,primary),
                              region=measure(screen,crop)), indent=2))
