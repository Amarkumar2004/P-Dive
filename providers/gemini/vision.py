"""Offline-only Gemini Vision contract. This module has no API client or sender."""
import cv2
from google.genai import types
from engines.screen import Rect, sample
from engines.vision import Element


def sample_request():
    # This feasibility probe accepts no caller-supplied frame and never loads credentials.
    ok, buffer = cv2.imencode(".png", sample().pixels)
    if not ok:
        raise ValueError("Synthetic image encoding failed")
    return types.Content(role="user", parts=[
        types.Part.from_text(text="Read the UI. Return a JSON array of objects with label and "
                            "box_2d [ymin,xmin,ymax,xmax] in 0..1000. Do not perform actions."),
        types.Part.from_bytes(data=buffer.tobytes(), mime_type="image/png")])


def parse_regions(rows, bounds: Rect):
    if not isinstance(rows,list) or len(rows)>250:
        raise ValueError("Invalid region list")
    regions = []
    for row in rows:
        if not isinstance(row,dict) or set(row) != {"label","box_2d"}:
            raise ValueError("Invalid fields")
        label, coords = row["label"], row["box_2d"]
        if not isinstance(label,str) or not 0 < len(label.strip()) <= 200:
            raise ValueError("Invalid label")
        if not isinstance(coords,list) or len(coords)!=4 or not all(type(x) is int and 0<=x<=1000 for x in coords):
            raise ValueError("Invalid normalized coordinates")
        top,left,bottom,right = coords
        box = bounds.map_box(Rect(left,top,right-left,bottom-top),1000,1000)
        regions.append(Element("Suggestion", box, label.strip(), 0.0))
    return tuple(regions)
