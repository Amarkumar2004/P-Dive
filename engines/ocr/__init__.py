"""Offline OCR from the bundled RapidOCR ONNX models."""
from engines.screen import Rect
import numpy as np


class Reader:
    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)

    def read(self, image):
        results, _ = self.engine(image, use_cls=False)
        for points, text, score in results or ():
            if not text.strip() or not 0.55 <= score <= 1:
                continue
            corners = np.asarray(points)
            x, y = np.floor(corners.min(axis=0)).astype(int).tolist()
            r, b = np.ceil(corners.max(axis=0)).astype(int).tolist()
            if r > x and b > y:
                yield Rect(x,y,r-x,b-y), text.strip(), float(score)
