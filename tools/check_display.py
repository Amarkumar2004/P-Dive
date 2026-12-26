"""Manual Windows display test. Run python -m tools.check_display from the project root."""
import os
for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
    os.environ.pop(name, None)

import sys
import time
import ctypes
import json
import tkinter as tk
from unittest.mock import patch


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("Network disabled for display test")


sys.addaudithook(offline)
from desktop.vision import Viewer
from engines.screen import Rect, monitors
from engines import streaming

report = {}


def check(condition, name):
    if not condition:
        raise RuntimeError(name)
    report[name] = True


def main():
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    root = tk.Tk()
    viewer = Viewer(root)
    root.geometry("880x560+22+80")
    card = tk.Toplevel(root)
    card.title("P-Dive local display check")
    card.configure(bg="white")
    card.attributes("-topmost", True)
    card.geometry("660x430+970+120")
    card.resizable(False,False)
    label = tk.Label(card, text="SCREEN TEST", bg="white",fg="#192d48",font=("Arial",-40,"bold"))
    label.place(x=30,y=42,width=600,height=76)
    button = tk.Button(card, text="START",font=("Arial",-34,"bold"),fg="white",bg="#15479c",
                       borderwidth=0,highlightthickness=0,relief="flat",activebackground="#15479c",activeforeground="white")
    button.place(x=170,y=242,width=320,height=96)
    tile = tk.Frame(card,bg="#1bac55")
    tile.place(x=60,y=149,width=540,height=42)

    def pump(seconds):
        deadline=time.monotonic()+seconds
        while time.monotonic()<deadline:
            root.update()
            time.sleep(.009)

    def wait(predicate, stage, seconds=12):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            root.update()
            if predicate():
                return
            if viewer.session is None and stage not in ("esc","stop"):
                raise RuntimeError("session ended "+stage)
            time.sleep(.012)
        raise RuntimeError("timeout "+stage)

    def bounds(widget):
        return Rect(widget.winfo_rootx(),widget.winfo_rooty(),widget.winfo_width(),widget.winfo_height())

    def preview_color():
        photo=viewer.image
        if not photo:
            return None
        rgb=root.tk.call(str(photo),"get",photo.width()//2,round(photo.height()*170/430))
        return "green" if rgb[1]>rgb[0]+60 else "red" if rgb[0]>rgb[1]+60 else None

    def normalized(text):
        return "".join(text.upper().split())

    def matched(header,caption):
        if not viewer.result:
            return False
        elements=viewer.result.elements
        return any(normalized(e.text)==header for e in elements) and any(
            e.kind=="Control?" and normalized(e.text)==caption for e in elements)

    def clear(session,kind):
        wait(lambda:viewer.session is None,kind,2)
        pump(.35)
        for thread in session.threads:
            thread.join(3)
        check(all(not t.is_alive() for t in session.threads),kind+"_threads_ended")
        check(session.snapshot()[:3]==(None,None,0) and viewer.image is None and viewer.last is None
              and viewer.result is None and not viewer.list.size() and not viewer.info.get().startswith("Control?")
              and not any(viewer.canvas.type(item)=="image" for item in viewer.canvas.find_all()),kind+"_cleared")

    try:
        pump(.45)
        viewer.refresh.invoke()
        region=bounds(card)
        check(any(d.intersection(region)==region for d in viewer.displays),"physical_display")
        check(not viewer.mask().intersection(region),"separate_windows")
        report["region_px"]=[region.w,region.h]
        # Test-only allowlist: use MSS on just our window, never the surrounding desktop.
        def permitted(source):
            return [region] if any(d.intersection(region)==region for d in monitors(source)) else []
        viewer.displays=[region]
        viewer.combo["values"]=["Sample","Local test window"]
        def guard(event):
            if viewer.session and (bounds(card)!=region or not card.winfo_viewable()):
                viewer.stop()
        card.bind("<Configure>",guard)
        card.bind("<Unmap>",guard)
        with patch.object(streaming,"monitors",permitted):
            viewer.combo.current(1)
            viewer.start.invoke()
            first=viewer.session
            wait(lambda:preview_color()=="green","initial preview")
            check(not viewer.mode.get() and viewer.canvas.winfo_viewable(),"visible_preview")
            wait(lambda:matched("SCREENTEST","START"),"initial OCR")
            report["initial_ocr_ms"]=viewer.result.elapsed_ms
            check(viewer.list.size()>=2,"initial_text_and_button")
            initial=viewer.result.frame.captured
            label.config(text="UPDATE 42")
            button.config(text="READY")
            tile.configure(bg="#d42c35")
            changed=time.monotonic()
            wait(lambda:preview_color()=="red","preview refresh")
            report["refresh_ms"]=round((time.monotonic()-changed)*1000)
            wait(lambda:matched("UPDATE42","READY"),"changed OCR")
            check(viewer.result.frame.captured>initial,"updated_text_and_button")
            report["changed_ocr_ms"]=viewer.result.elapsed_ms
            wait(lambda:first.snapshot()[2]>0,"fps")
            report["capture_fps"]=first.snapshot()[2]
            i,e=next((i,e) for i,e in enumerate(viewer.result.elements) if normalized(e.text)=="READY")
            area=bounds(button)
            truth=(area.x+area.w//2,area.y+area.h//2)
            report["button_error_px"]=[abs(a-b) for a,b in zip(e.center,truth)]
            check(max(report["button_error_px"])<=4,"button_geometry")
            viewer.list.selection_set(i)
            viewer.list.event_generate("<<ListboxSelect>>")
            pump(.12)
            check(viewer.mode.get() and str(e.center) in viewer.info.get(),"selection")
            w,h=viewer.image.width(),viewer.image.height()
            x=(viewer.canvas.winfo_width()-w)//2+round((truth[0]-region.x)*w/region.w)
            y=(viewer.canvas.winfo_height()-h)//2+round((truth[1]-region.y)*h/region.h)
            viewer.canvas.event_generate("<Motion>",x=x,y=y)
            position=tuple(map(int, viewer.coord.get().strip("()").split(",")))
            report["pointer_error_px"]=[abs(a-b) for a,b in zip(position,truth)]
            check(max(report["pointer_error_px"])<=2,"preview_mapping")
            viewer.end.invoke()
            clear(first,"stop")
            viewer.combo.current(1)
            viewer.start.invoke()
            second=viewer.session
            wait(lambda:matched("UPDATE42","READY"), "restart")
            check(second is not first and preview_color()=="red","restart")
            viewer.canvas.focus_force()
            pump(.15)
            check(root.focus_get() is viewer.canvas,"focused")
            viewer.canvas.event_generate("<KeyPress-Escape>")
            clear(second,"esc")
    finally:
        viewer.close()


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        report["failure"]=str(error) if type(error) is RuntimeError else type(error).__name__
        report["line"]=__import__("traceback").extract_tb(error.__traceback__)[-1].lineno
        print(json.dumps(report))
        sys.exit(1)
    print(json.dumps(report))
