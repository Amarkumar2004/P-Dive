"""Local Windows UI Automation. No screenshots, action executor or cloud service here."""
import json
import os
from pathlib import Path
import re
import subprocess

import numpy as np
from engines.screen import Rect
from engines.vision import Element, Analysis

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(__file__).with_name("ShellReader.cs")
EXE = ROOT / ".runtime" / "pdive-shell" / "ShellReader.exe"
NAV = {"backButton":"Back", "forwardButton":"Forward", "upButton":"Up one level",
       "refreshButton":"Refresh"}


def build():
    """Compile our own source with the .NET Framework already in Windows."""
    framework = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319"
    EXE.parent.mkdir(parents=True, exist_ok=True)
    refs = ["/r:" + str(framework / "WPF" / (name+".dll")) for name in
            ("WindowsBase", "UIAutomationClient", "UIAutomationTypes")]
    subprocess.run([str(framework/"csc.exe"), "/nologo", "/platform:x64", "/optimize+",
                    "/out:"+str(EXE), *refs, "/r:System.Web.Extensions.dll",str(SOURCE)],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=12,
                   creationflags=subprocess.CREATE_NO_WINDOW,env=environment())


def environment():
    return {k:v for k,v in os.environ.items() if k.upper() in
            {"SYSTEMROOT","WINDIR","TEMP","TMP","PATH","LOCALAPPDATA","USERPROFILE"}}


def read(region, verify=False):
    if not EXE.exists() or SOURCE.stat().st_mtime_ns > EXE.stat().st_mtime_ns:
        build()
    proc = subprocess.run([str(EXE),str(region.x),str(region.y),str(region.w),str(region.h),
                           *(["--check"] if verify else [])], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=5,env=environment(),
                          creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(proc.stdout.decode("utf-8-sig"))


def classify(row, hint=""):
    """Use explicit shell semantics only. Positions never imply a role."""
    typ = row["type"]
    name = " ".join(row["name"].split())[:240]
    role, label, unsure = "Unknown", "Unidentified icon", True
    if typ == "nav" and row["id"] in NAV:
        role, label, unsure = "Navigation", NAV[row["id"]], False
    elif typ == "item":
        role, label, unsure = "Explorer item", name or "Unnamed item", not name
    elif typ == "app":
        role, label, unsure = "App", name or "Unnamed app", not name
    elif typ == "taskbar":
        role, label, unsure = "Taskbar", name or "Unnamed button", not name
    elif typ == "tray":
        role = "Tray"
        patterns = {
            "Hidden icons": r"\b(hidden icons|show hidden icons|taskbar overflow)\b|छिपे हुए चिह्न",
            "Volume": r"\b(volume|speakers?|audio output)\b|वॉल्यूम",
            "Battery": r"\bbattery\b|बैटरी",
            "Network": r"\b(network|ethernet|wi-?fi)\b|नेटवर्क",
        }
        matches = [key for key,pat in patterns.items() if re.search(pat,name,re.I)]
        if len(matches)==1:
            label, unsure = matches[0], False
            if label=="Network":
                # Don't infer a transport from an SSID or network name in a tooltip.
                if re.match(r"^Ethernet\b",name,re.I):
                    label = "Network / Ethernet"
                elif re.match(r"^Wi-?Fi\b",name,re.I):
                    label = "Network / Wi-Fi"
                elif hint in ("Ethernet","Wireless80211"):
                    label += " / " + ("Ethernet" if hint=="Ethernet" else "Wi-Fi") + "?"
        elif len(matches)>1:
            label = "Multiple signals: " + " / ".join(matches)
        elif name:
            label = name
    return Element(role,Rect(*row["box"]),label,None,source="Windows",uncertain=unsure,
                   enabled=row["enabled"])


def decode(payload, region, mask=None):
    items=[]
    for row in payload["rows"]:
        e=classify(row,payload.get("hint",""))
        if e.box.intersection(region)!=e.box or (mask and e.box.intersection(mask)):
            continue
        items.append(e)
    return tuple(items)


def stable(item, before, after):
    if before.bounds != after.bounds:
        return False
    b=item.box
    x,y=b.x-before.bounds.x,b.y-before.bounds.y
    if x<0 or y<0 or x+b.w>before.bounds.w or y+b.h>before.bounds.h:
        return False
    a=before.pixels[y:y+b.h,x:x+b.w]
    z=after.pixels[y:y+b.h,x:x+b.w]
    return np.array_equal(a,z)


def merge(analysis, items, status="Windows + OCR"):
    """Prefer a named native control over OCR text at its center."""
    def duplicate(e):
        for item in items:
            if item.uncertain:
                continue
            overlap=item.box.intersection(e.box)
            if overlap and overlap.w*overlap.h >= 0.65*e.box.w*e.box.h:
                return True
        return False

    order={"Navigation":0, "App":1,"Tray":2,"Taskbar":3,"Explorer item":4}
    native=sorted(items,key=lambda e:(order.get(e.kind,5),e.box.y,e.box.x))
    rest=[e for e in analysis.elements if not duplicate(e)]
    return Analysis(analysis.frame,tuple(native+rest),analysis.elapsed_ms,status)
