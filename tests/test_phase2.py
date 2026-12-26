"""Only generated pixels. No actual monitor, input, cloud call or credentials."""
import socket
import threading
import time
import numpy as np
import pytest
import mss
from desktop.vision import render
from engines.screen import Rect, Frame, monitors, capture, sample
from engines.vision import analyze
from engines.streaming import Session
from engines.ocr import Reader
from providers.gemini.vision import parse_regions, sample_request


@pytest.fixture(autouse=True)
def isolation(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("No desktop capture or network allowed")
    monkeypatch.setattr(socket.socket,"connect",blocked)
    monkeypatch.setattr(mss,"MSS",blocked)
    monkeypatch.delenv("GEMINI_API_KEY",raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY",raising=False)


class Display:
    monitors = [dict(left=-200,top=-20,width=300,height=120),
                dict(left=0,top=0,width=100,height=100),dict(left=-200,top=-20,width=200,height=120)]
    def __init__(self):
        self.calls = 0
        self.closed = False
    def __enter__(self):
        return self
    def __exit__(self,*args):
        self.closed = True
    def grab(self, rect):
        self.calls += 1
        return np.full((rect["height"],rect["width"],4), 190, np.uint8)


def test_secondary_screen_coordinates_and_mask():
    source = Display()
    bounds = monitors(source)
    assert len(bounds) == 2
    frame = capture(source,bounds[1],Rect(-205,-30,10,15))
    assert tuple(frame.pixels[4,4]) == (39,32,25)
    assert tuple(frame.pixels[5,5]) == (190,190,190)
    assert frame.bounds.point(50,30,100,60) == (-100,40)
    assert not frame.pixels.flags.writeable


def test_capture_dimension_guard():
    with pytest.raises(ValueError):
        Frame(Rect(0,0,10,20), np.zeros((10,20,3),np.uint8), 0)


def test_box_clipping_and_scaling():
    bounds = Rect(-1600,50,1600,900)
    assert bounds.map_box(Rect(-1,-1,401,226),800,450) == Rect(-1600,50,800,450)
    with pytest.raises(ValueError):
        bounds.point(800,0,800,450)
    with pytest.raises(ValueError):
        bounds.map_box(Rect(-15,2,10,2),800,450)


def test_large_screen_maps_to_desktop():
    class Fake:
        def read(self, image):
            assert image.shape[:2] == (900,1600)
            yield Rect(100,100,200,40),"OK",.97
    frame = Frame(Rect(-3200,0,3200,1800),np.zeros((1800,3200,3),np.uint8),0)
    item, = analyze(frame,Fake()).elements
    assert item.center == (-2800,240)


def test_sample_real_ocr_and_preview():
    frame = sample()
    result = analyze(frame,Reader())
    by_name = {e.text.lower():e for e in result.elements}
    assert {"sound settings","input device","usb microphone","test"} <= by_name.keys()
    assert by_name["test"].kind == "Control?"
    assert by_name["test"].confidence>.85
    x,y=by_name["test"].center
    assert 50<x<305 and 352<y<438
    preview=render(frame,(440,400),result.elements,0)
    assert preview.size == (440,260)


def test_sample_request_only():
    request = sample_request()
    assert request.parts[1].inline_data.mime_type == "image/png"
    box, = parse_regions([{"label":"TEST","box_2d":[100,200,300,400]}],Rect(-1000,0,1000,500))
    assert box.box == Rect(-800,50,200,100)


@pytest.mark.parametrize("coords", [[0,0,1001,2],[20,10,10,40],[0,0,True,4],[1,2,3],[-1,2,3,4]])
def test_bad_cloud_boxes(coords):
    with pytest.raises(ValueError):
        parse_regions([{"label":"OK","box_2d":coords}],Rect(0,0,40,40))


class EmptyReader:
    def read(self,image):
        return []


def finish(session):
    for thread in session.threads:
        thread.join(timeout=3)
        assert not thread.is_alive()


def test_sample_never_opens_desktop():
    session=Session(reader_factory=EmptyReader)
    session.start()
    finish(session)
    assert session.snapshot()[1] is not None
    session.stop()
    assert session.snapshot() == (None,None,0,None)


def test_disconnect_stops_before_grab():
    display=Display()
    session=Session(Rect(100,10,200,200),source_factory=lambda:display,reader_factory=EmptyReader)
    session.start()
    finish(session)
    assert session.snapshot()[3] and not display.calls and display.closed


def test_stop_cancels_late_ocr():
    started,release=threading.Event(),threading.Event()
    class Slow:
        def read(self,image):
            started.set()
            release.wait(3)
            return []
    display=Display()
    session=Session(monitors(display)[0],source_factory=lambda:display,reader_factory=Slow)
    session.start()
    assert started.wait(2)
    session.stop()
    release.set()
    finish(session)
    assert session.snapshot()==(None,None,0,None) and display.closed
    with pytest.raises(RuntimeError):
        session.start()


def test_unchanged_frame_reuses_analysis():
    calls=[]
    class Count:
        def read(self,image):
            calls.append(1)
            return []
    display=Display()
    session=Session(monitors(display)[1],source_factory=lambda:display,reader_factory=Count)
    session.start()
    deadline=time.monotonic()+3
    while display.calls<6 and time.monotonic()<deadline:
        time.sleep(.02)
    session.stop()
    finish(session)
    assert display.calls>=6 and len(calls)==1


def test_latest_frame_wins_under_slow_ocr():
    class Changing(Display):
        def grab(self, rect):
            pixels = super().grab(rect)
            pixels[:] = min(self.calls, 5)
            return pixels

    first, resume = threading.Event(), threading.Event()
    observed = []
    class Paused:
        def read(self, image):
            observed.append(int(image[0,0,0]))
            if len(observed)==1:
                first.set()
                resume.wait(3)
            return []

    source=Changing()
    session=Session(monitors(source)[0],source_factory=lambda:source,reader_factory=Paused)
    session.start()
    try:
        assert first.wait(2)
        deadline=time.monotonic()+3
        while source.calls<5 and time.monotonic()<deadline:
            time.sleep(.02)
        resume.set()
        while len(observed)<2 and time.monotonic()<deadline:
            time.sleep(.02)
        assert observed == [1,5]
    finally:
        resume.set()
        session.stop()
        finish(session)


def test_hidden_window_default_and_clear():
    import tkinter as tk
    from desktop.vision import Viewer
    root=tk.Tk()
    root.withdraw()
    app=Viewer(root)
    try:
        assert app.combo.current()==0 and app.session is None
        app.begin()
        end=time.monotonic()+15
        while app.result is None and time.monotonic()<end:
            root.update()
            time.sleep(.03)
        assert app.result and app.list.size()==4
        app.list.selection_set(3)
        app.select(None)
        assert "Center" in app.info.get()
        app.stop()
        assert app.list.size()==0 and app.session is None and app.last is None and app.image is None
    finally:
        app.close()
