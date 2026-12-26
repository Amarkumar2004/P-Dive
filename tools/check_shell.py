"""Interactive, opt-in local check. No raw pixels, identifiers or UI strings in output."""
import os
import sys
import ctypes as ct
from ctypes import wintypes as wt
import time
import json
from collections import Counter
from contextlib import contextmanager

for name in ("GEMINI_API_KEY","GOOGLE_API_KEY"):
    os.environ.pop(name,None)


def offline(event,args):
    if event in ("socket.connect","socket.getaddrinfo","socket.sendto"):
        raise RuntimeError("Network disabled")


sys.addaudithook(offline)
from engines.screen import available
from engines.streaming import Session
from engines.vision import shell
import numpy as np

u=ct.WinDLL("user32")
u.SetProcessDpiAwarenessContext(ct.c_void_p(-4))
u.FindWindowW.argtypes=[wt.LPCWSTR,wt.LPCWSTR]
u.FindWindowW.restype=wt.HWND
u.GetWindow.argtypes=[wt.HWND,wt.UINT]
u.GetWindow.restype=wt.HWND
u.SetWindowPos.argtypes=[wt.HWND,wt.HWND,ct.c_int,ct.c_int,ct.c_int,ct.c_int,wt.UINT]


@contextmanager
def show_explorer():
    handle=u.FindWindowW("CabinetWClass",None)
    if not handle or u.IsIconic(handle):
        raise RuntimeError("No open Explorer")
    old=u.GetWindow(handle,3)
    flags=0x13  # no change to activation, size or position
    topmost = bool(u.GetWindowLongW(handle,-20)&8)
    try:
        if not u.SetWindowPos(handle,-1,0,0,0,0,flags):
            raise RuntimeError("Cannot foreground Explorer")
        time.sleep(.4)
        yield
    finally:
        if not topmost:
            u.SetWindowPos(handle,-2,0,0,0,0,flags)
        if old and u.IsWindow(old) and not (u.GetWindowLongW(old,-20)&8):
            u.SetWindowPos(handle,old,0,0,0,0,flags)


def check():
    primary=next(r for r in available() if (r.x,r.y)==(0,0))
    session=Session(primary)
    result=None
    with show_explorer():
        initial=Counter(row["type"] for row in shell.read(primary)["rows"])
        print("Initial role counts",dict(initial))
        session.start()
        try:
            end=time.monotonic()+35
            while time.monotonic()<end:
                _, result, _, error=session.snapshot()
                if error:
                    raise RuntimeError("Vision worker failed")
                if result and result.method!='Windows / OCR pending':
                    break
                time.sleep(.1)
            if not result or result.method=="Windows / OCR pending":
                raise RuntimeError("OCR deadline")
            check=shell.read(primary,verify=True)
        finally:
            session.stop()
            for worker in session.threads:
                worker.join(6)
    # Never print an element, a window title, a filename, an image, or actual OCR strings.
    fresh={shell.classify(row,check["hint"]):row["hit"] for row in check["rows"]}
    counts=Counter()
    counts["native_nav"]=sum(e.kind=="Navigation" for e in fresh)
    counts["native_items"]=sum(e.kind=="Explorer item" for e in fresh)
    for e in result.elements:
        if e.source!="Windows":
            counts["ocr_regions"]+=1
            continue
        role=e.kind
        if e.kind=="Navigation":
            role="back" if e.text=="Back" else "other_navigation"
        if e.kind=="Tray":
            role="other_tray"
            for prefix,category in (("Network","network"),("Hidden icons","chevron"),
                                    ("Volume","volume"),("Battery","battery")):
                if e.text.startswith(prefix):
                    role=category
                    break
            if e.text=="Network / Ethernet?":
                counts["ethernet_inferred"]+=1
        counts[role]+=1
        if e.tentative:
            counts[role+"_uncertain"]+=1
        if e in fresh:
            counts[role+"_repeat"]+=1
        if fresh.get(e):
            counts[role+"_point_match"]+=1
        x,y=e.center
        x-=primary.x
        y-=primary.y
        radius=min(14,e.box.w//2,e.box.h//2)
        roi=result.frame.pixels[y-radius:y+radius,x-radius:x+radius]
        if roi.size and np.ptp(roi.astype(float).mean(axis=2))>25:
            counts[role+"_center_contrast"]+=1
    counts["read_errors"]=check["skipped"]
    counts["stopped"]=int(all(not worker.is_alive() for worker in session.threads))
    print(json.dumps(counts))


if __name__=="__main__":
    try:
        check()
    except Exception as exc:
        print("Local check failed",type(exc).__name__)
        sys.exit(1)

