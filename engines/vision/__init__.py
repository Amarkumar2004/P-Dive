"""Text regions and candidate controls. Observation only."""
from dataclasses import dataclass
from time import perf_counter
import cv2
from engines.screen import Frame, Rect


@dataclass(frozen=True)
class Element:
    kind: str
    box: Rect
    text: str
    confidence: float | None
    source: str = "OCR"
    uncertain: bool = False
    enabled: bool | None = None

    @property
    def tentative(self):
        return (self.uncertain or self.kind=="Control?" or self.text.endswith("?")
                or (self.confidence is not None and self.confidence < .85))

    @property
    def display(self):
        marker = "[?] " if self.tentative else ""
        state = " (disabled)" if self.enabled is False else ""
        return f"{marker}{self.kind} | {self.text}{state}"


    @property
    def center(self):
        return self.box.x + self.box.w//2, self.box.y + self.box.h//2


@dataclass(frozen=True, eq=False)
class Analysis:
    frame: Frame
    elements: tuple[Element, ...]
    elapsed_ms: int
    method: str = 'OCR'


def controls(image):
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 45, 125)
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        x,y,w,h = cv2.boundingRect(contour)
        if not (44 <= w <= width * .97 and 20 <= h <= min(165, height*.4) and w >= h*1.2):
            continue
        if cv2.contourArea(contour) < .78*w*h:
            continue
        box = Rect(x,y,w,h)
        if any(abs(b.x-x)+abs(b.y-y)+abs(b.w-w)+abs(b.h-h) <= 18 for b in boxes):
            continue
        boxes.append(box)
        if len(boxes) >= 250:
            break
    return sorted(boxes, key=lambda b: b.w*b.h)


def analyze(frame, reader):
    started = perf_counter()
    scale = min(1, 1600 / max(frame.bounds.w,frame.bounds.h))
    image = frame.pixels if scale == 1 else cv2.resize(frame.pixels, None, fx=scale, fy=scale,
                                                        interpolation=cv2.INTER_AREA)
    h,w = image.shape[:2]
    boxes = controls(image)
    groups = {}
    elements = []
    for label, text, score in reader.read(image):
        label = Rect(0,0,w,h).intersection(label)
        if not label:
            continue
        owner = next((box for box in boxes if box.intersection(label) == label), None)
        if owner:
            groups.setdefault(owner, []).append((text,score))
        else:
            elements.append(Element("Text",frame.bounds.map_box(label,w,h),text,score))
    for box, labels in groups.items():
        elements.append(Element("Control?", frame.bounds.map_box(box,w,h),
                                " ".join(v for v,_ in labels),min(s for _,s in labels)))
    elements.sort(key=lambda item:(item.box.y,item.box.x))
    return Analysis(frame, tuple(elements), round((perf_counter()-started)*1000))
