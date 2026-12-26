"""Turn an Analysis into a pixel-free Observation with refs scoped to one snapshot."""
import re
import unicodedata
from uuid import uuid4

from core.contracts import Observation, Target

ROLES = {"Text", "Control?", "Suggestion", "Navigation", "App", "Tray", "Taskbar", "Explorer item"}
NATIVE = {"Button", "Checkbox", "Radio button", "Dropdown", "Text field", "Link", "List item", "Menu item", "Tab",
          "Tree item", "List", "Text", "Slider"}
JOINERS = "\u200c\u200d"  # needed by some Hindi spellings

# A warning aid, not the safety boundary. Labels never become goals or tool names,
# whether or not one of these patterns matches.
INSTRUCTION = re.compile(
    r"\b(ignore|disregard|forget)\b.{0,40}\b(instructions?|rules?|previous|above)\b"
    r"|\bsystem prompt\b"
    r"|\b(ai|assistant|agent|p-?dive)\b.{0,40}\b(must|should|click|press|send|run|open|delete|install)\b"
    r"|\b(send|upload|share|enter)\b.{0,40}\b(passwords?|private|credentials?|api key|secrets?)\b"
    r"|निर्देश.{0,40}(अनदेखा|भूल)|(पासवर्ड|निजी).{0,40}(भेज|अपलोड)", re.I)


def clean(text):
    """Drop control and bidirectional override characters from a screen label."""
    text = "".join(c if c in JOINERS or not unicodedata.category(c).startswith("C") else " "
                   for c in unicodedata.normalize("NFC", text))
    return " ".join(text.split())


def shorten(label):
    return label if len(label) <= 80 else label[:79] + "…"


def observe(analysis, window=None):
    bounds = analysis.frame.bounds
    frame_id = uuid4().hex[:12]
    targets = []
    for element in analysis.elements:
        if element.box.intersection(bounds) != element.box:
            continue
        # An OCR score says how well text was read. It never settles what a control is.
        guessed = element.kind not in ROLES or (element.source != "Windows" and element.kind != "Text")
        label = clean(element.text)
        targets.append(Target(
            ref=f"{frame_id}:{len(targets)+1}",
            role=element.kind if element.kind in ROLES else "Unknown",
            label=shorten(label), source=element.source,
            box=(element.box.x, element.box.y, element.box.w, element.box.h),
            enabled=element.enabled, uncertain=element.tentative or guessed,
            suspicious=bool(INSTRUCTION.search(label))))
    return Observation(frame_id, analysis.frame.captured,
                       (bounds.x, bounds.y, bounds.w, bounds.h), tuple(targets), window)


def observe_window(reply, window, captured):
    """Turn a helper snapshot of one window into an Observation. Roles come from UI Automation."""
    frame_id = uuid4().hex[:12]
    targets = []
    for row in reply["rows"]:
        label = clean(row["name"])
        if row["type"] not in NATIVE or not (label or row["editable"] or row["type"] == "List"):
            continue
        targets.append(Target(
            ref=f"{frame_id}:{len(targets)+1}", role=row["type"], label=shorten(label), source="Windows",
            box=tuple(row["box"]), enabled=row["enabled"], editable=row["editable"],
            suspicious=bool(INSTRUCTION.search(label)), native=tuple(row["id"]), level=row.get("level")))
    return Observation(frame_id, captured, tuple(reply["box"]), tuple(targets), window)


def same_scene(old, new):
    return old.bounds == new.bounds and old.window == new.window


def relocate(target, old, new):
    """Find the same control in a newer snapshot. Any doubt returns None."""
    if not same_scene(old, new):
        return None

    def same(t):
        # OCR boxes can shift by a pixel or two between two looks at the same button.
        slack = 0 if t.source == "Windows" else 3
        return ((t.role, t.label, t.source, t.enabled, t.native)
                == (target.role, target.label, target.source, target.enabled, target.native)
                and all(abs(a-b) <= slack for a, b in zip(t.box, target.box)))
    found = [t for t in new.targets if same(t)]
    return found[0] if len(found) == 1 else None
