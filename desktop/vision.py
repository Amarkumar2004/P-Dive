"""On-demand local viewer. No network client, file output, microphone or input automation."""
import ctypes
import sys
import time
import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk, ImageDraw
from engines.screen import Rect, available
from engines.streaming import Session

INK, MUTED, MINT, BG, CARD = "#141414", "#7b7b82", "#141414", "#fafafa", "#ffffff"


def render(frame, size, elements=(), selected=-1):
    width, height = size
    ratio = min(width/frame.bounds.w, height/frame.bounds.h)
    w, h = max(1,int(frame.bounds.w*ratio)), max(1,int(frame.bounds.h*ratio))
    image = Image.fromarray(frame.pixels[:,:,::-1]).resize((w,h),Image.Resampling.BILINEAR)
    draw = ImageDraw.Draw(image)
    for i, element in enumerate(elements):
        box = element.box
        x = int((box.x-frame.bounds.x)*w/frame.bounds.w)
        y = int((box.y-frame.bounds.y)*h/frame.bounds.h)
        color = ("#000000" if selected == i else "#b9b9bf" if element.tentative
                 else "#3f3f44" if element.source=="Windows" else "#7b7b82")
        draw.rectangle((x,y,x+max(1,int(box.w*w/frame.bounds.w))-1,
                        y+max(1,int(box.h*h/frame.bounds.h))-1),outline=color,width=4 if selected==i else 2)
    return image


class Viewer:
    def __init__(self, root):
        self.root = root
        root.title("P-Dive   /   Local vision")
        root.geometry("1100x675")
        root.minsize(860,520)
        root.configure(bg=BG)
        self.session = self.result = self.last = self.image = None
        self.displays = []
        self.mode = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Ready   /   Capture off")
        self.detail = tk.StringVar(value="No screen data saved or uploaded")
        top = tk.Frame(root,bg=BG)
        top.pack(fill="x",padx=22,pady=(18,12))
        self.label(top,"P-Dive   /   Vision",18,INK).pack(side="left")
        self.label(top,"LOCAL ONLY",10,MINT).pack(side="right")
        bar = tk.Frame(root,bg=BG)
        bar.pack(fill="x",padx=22,pady=(0,14))
        self.combo = ttk.Combobox(bar,state="readonly",width=30,values=["Sample  /  Sound settings"])
        self.combo.current(0)
        self.combo.pack(side="left",ipady=4)
        self.refresh = self.button(bar,"Find displays",self.find)
        self.start = self.button(bar,"Start",self.begin,MINT)
        self.end = self.button(bar,"Stop (Esc)",self.stop,"#b9b9bf")
        self.end.config(state="disabled")
        tk.Checkbutton(bar,text="Analyzed frame",variable=self.mode,command=self.redraw,
                       bg=BG,fg=INK,selectcolor=CARD,activebackground=BG,activeforeground=INK,
                       font=("Segoe UI",10)).pack(side="right")
        body = tk.Frame(root,bg=BG)
        body.pack(fill="both",expand=True,padx=22)
        panel = tk.Frame(body,bg=CARD,width=300)
        panel.pack(side="right",fill="y",padx=(12,0))
        panel.pack_propagate(False)
        self.label(panel,"Windows roles & OCR",11,INK).pack(anchor="w",padx=14,pady=12)
        self.list = tk.Listbox(panel,bg=CARD,fg=INK,activestyle="none",highlightthickness=0,
                               selectbackground="#141414",selectforeground="white",borderwidth=0,
                               exportselection=False,font=("Segoe UI",10))
        scroll = ttk.Scrollbar(panel,command=self.list.yview)
        scroll.pack(side="right",fill="y")
        self.list.configure(yscrollcommand=scroll.set)
        self.list.pack(expand=True,fill="both",padx=10)
        self.list.bind("<<ListboxSelect>>",self.select)
        self.info = tk.StringVar(value="[?] Uncertain role, name or connection type. Select a row for details.")
        self.label(panel,self.info,10,MINT,wraplength=270,justify="left").pack(fill="x",padx=12,pady=12)
        self.canvas = tk.Canvas(body,bg="#ededef",highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.canvas.bind("<Configure>",self.redraw)
        self.canvas.bind("<Motion>",self.pointer)
        self.canvas.bind("<Leave>",lambda _:self.coord.set(""))
        bottom = tk.Frame(root,bg=BG)
        bottom.pack(fill="x",padx=22,pady=14)
        self.label(bottom,self.status,10,MINT).pack(side="left")
        self.label(bottom,self.detail,10,MUTED).pack(side="right")
        self.coord=tk.StringVar(value="")
        self.label(bottom,self.coord,10,INK).pack(side="right",padx=12)
        root.bind("<Escape>",lambda _:self.stop())
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.after(100,self.poll)

    def label(self,parent,text,size,color,**kw):
        content = {"text":text} if isinstance(text,str) else {"textvariable":text}
        return tk.Label(parent,bg=parent["bg"],fg=color,font=("Segoe UI",size),**content,**kw)

    def button(self,parent,title,command,color="#ededef"):
        b=tk.Button(parent,text=title,command=command,bg=color,fg="white" if color==MINT else INK,relief="flat",
                    padx=11,pady=5,font=("Segoe UI",10,"bold"))
        b.pack(side="left",padx=(9,0))
        return b

    def find(self):
        try:
            self.displays=available()
        except Exception:
            self.status.set("Display list unavailable")
            return
        self.combo["values"]=["Sample  /  Sound settings"] + [
            f"Display {i}  /  {r.w} x {r.h}  ({r.x}, {r.y})" for i,r in enumerate(self.displays,1)]
        self.combo.current(0)
        self.status.set("Select a display and press Start for local capture.")

    def mask(self):
        r=self.root
        if r.state() == 'iconic':
            return None
        return Rect(r.winfo_rootx()-14,r.winfo_rooty()-50,r.winfo_width()+28,r.winfo_height()+66)

    def begin(self):
        if self.session:
            return
        i=self.combo.current()
        if i < 0:
            return
        self.mode.set(i == 0)
        self.session=Session(self.displays[i-1] if i else None)
        self.session.start(self.mask())
        self.status.set("LIVE   /   Loading OCR" if i else "Sample   /   Loading OCR")
        self.start.config(state="disabled")
        self.refresh.config(state="disabled")
        self.combo.config(state="disabled")
        self.end.config(state="normal")

    def stop(self):
        if self.session:
            self.session.stop()
        self.session=self.result=self.last=self.image=None
        self.list.delete(0,"end")
        self.info.set("[?] Uncertain role, name or connection type. Select a row for details.")
        self.combo.config(state="readonly")
        self.combo.current(0)
        self.refresh.config(state="normal")
        self.start.config(state="normal")
        self.end.config(state="disabled")
        self.coord.set("")
        self.status.set("Stopped   /   Capture off")
        self.detail.set("No screen data saved or uploaded")
        self.redraw()

    def close(self):
        self.stop()
        self.root.destroy()

    def poll(self):
        if self.session:
            self.session.set_mask(self.mask())
            frame, result, fps, error = self.session.snapshot()
            if error:
                self.stop()
                self.status.set(error)
            else:
                fresh = result is not self.result
                if fresh:
                    index=self.list.curselection()
                    prior=self.result.elements[index[0]] if self.result and index else None
                    first=self.list.yview()[0] if self.list.size() else 0
                    self.result=result
                    self.list.delete(0,"end")
                    self.info.set("[?] Uncertain role, name or connection type. Select a row for details.")
                    for e in result.elements:
                        self.list.insert("end", e.display[:170])
                        if e.tentative:
                            self.list.itemconfigure("end",fg="#7b7b82")
                    self.list.yview_moveto(first)
                    if prior and prior in result.elements:
                        self.list.selection_set(result.elements.index(prior))
                        self.select(None,inspect=False)
                source = f"LIVE   /   {fps} fps" if self.session.region else "Sample   /   Capture off"
                self.status.set(source + ("   /   OCR loading" if not result else f"   /   {len(result.elements)} regions"))
                if result:
                    age = time.monotonic()-result.frame.captured
                    timing = f" {result.elapsed_ms} ms" if result.elapsed_ms else ""
                    self.detail.set(f"{result.method}{timing}   /   Frame {age:.1f}s old")
                if fresh or (frame is not self.last and not (result and self.mode.get())):
                    self.last=frame
                    self.redraw()
                elif frame:
                    self.last=frame
        self.root.after(100,self.poll)

    def select(self,event,inspect=True):
        index = self.list.curselection()
        if self.result and index:
            e=self.result.elements[index[0]]
            detail = e.source if e.confidence is None else f"OCR {e.confidence:.0%}"
            if e.tentative:
                detail += " / uncertain"
            self.info.set(f"{e.display[:95]}\n{detail}\nCenter {e.center}   /   {e.box.w} x {e.box.h} px")
            if inspect:
                self.mode.set(True)
                self.redraw()

    def pointer(self,event):
        if not self.image or not self.last:
            return
        frame=self.result.frame if self.mode.get() and self.result else self.last
        w,h=self.image.width(),self.image.height()
        x=event.x-(self.canvas.winfo_width()-w)//2
        y=event.y-(self.canvas.winfo_height()-h)//2
        self.coord.set(str(frame.bounds.point(x,y,w,h)) if 0<=x<w and 0<=y<h else "")

    def redraw(self,event=None):
        c=self.canvas
        c.delete("all")
        size=(max(1,c.winfo_width()),max(1,c.winfo_height()))
        if not self.last:
            c.create_text(size[0]//2,size[1]//2,fill=MUTED,font=("Segoe UI",12),justify="center",
                          text="Start the sample to preview OCR.\nFor local capture, find and choose a display.")
            return
        result=self.result if self.mode.get() else None
        index=self.list.curselection()
        view=render(result.frame if result else self.last, size, result.elements if result else (),
                    index[0] if index else -1)
        self.image=ImageTk.PhotoImage(view)
        c.create_image((size[0]-view.width)//2,(size[1]-view.height)//2,anchor="nw",image=self.image)


def run():
    if sys.platform=="win32":
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    root=tk.Tk()
    Viewer(root)
    root.mainloop()
    return 0

def check_sample():
    """No display enumeration, capture, key access, or network calls."""
    from engines.screen import sample
    from engines.ocr import Reader
    from engines.vision import analyze
    result = analyze(sample(), Reader())
    print("P-Dive  |  Generated sample only  |  Local OCR")
    for e in result.elements:
        print(f"{e.kind:9} {e.text:24} {e.confidence:5.1%}   center {e.center}")
    print(f"Analysis: {result.elapsed_ms} ms")
    return 0 if any(e.text.upper()=="TEST" and e.kind=="Control?" for e in result.elements) else 1
