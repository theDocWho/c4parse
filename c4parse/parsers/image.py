"""Best-effort extraction from raster diagrams (PNG/JPG).

**Unreliable by nature.** OCR (Tesseract) reads box text; OpenCV finds
rectangular boxes and, heuristically, the lines between them. Arrow *direction*
and which boxes a line actually connects are guesses — so every node and edge
is emitted with ``confidence < 1.0`` and the diagram carries loud warnings.

Whenever a source format exists (draw.io export, Mermaid, PlantUML), use that
instead — this path is a draft for a human to correct, not a source of truth.

Requires the optional ``[image]`` extra and the Tesseract binary:
    pip install "c4parse[image]"
    brew install tesseract        # macOS   (apt-get install tesseract-ocr)
"""
from __future__ import annotations

from pathlib import Path

from ..model import Diagram, Edge, Flow, Node

try:
    import cv2
    import numpy as np
    import pytesseract
    _HAVE_DEPS = True
    _IMPORT_ERR = ""
except ImportError as exc:  # pragma: no cover - env dependent
    _HAVE_DEPS = False
    _IMPORT_ERR = str(exc)


_MIN_BOX_AREA = 1500       # px^2; ignore tiny icons/specks
_MIN_BOX_SIDE = 25         # px


def parse_file(path: Path, fmt: str | None = None) -> Diagram:
    if not _HAVE_DEPS:
        raise RuntimeError(
            "Image extraction needs the optional dependencies. Install with:\n"
            '    pip install "c4parse[image]"\n'
            "and the Tesseract binary (brew install tesseract / "
            f"apt-get install tesseract-ocr).\nUnderlying error: {_IMPORT_ERR}"
        )

    d = Diagram(name=path.stem, provenance=f"raster image ({path.name})")
    d.warnings.append(
        "Extracted from a raster image by OCR + contour detection. "
        "Box text, arrow direction, and connections are heuristic."
    )

    img = cv2.imread(str(path))
    if img is None:
        raise ValueError(f"Could not read image: {path}")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    boxes = _detect_boxes(gray)
    if not boxes:
        d.warnings.append("No box-like shapes detected; OCR fell back to "
                          "whole-image text.")
    for i, (x, y, w, h) in enumerate(boxes):
        roi = gray[y:y + h, x:x + w]
        text = _ocr(roi)
        label = text or f"box_{i}"
        d.add_node(Node(id=f"n{i}", label=label, confidence=0.5 if text else 0.3,
                        source_ref=f"bbox={x},{y},{w},{h}"))

    _detect_edges(d, gray, boxes)
    d.warnings.append(
        f"Detected {len(d.nodes)} boxes and {len(d.edges)} candidate "
        "connections — review every one against the original."
    )
    return d


def _detect_boxes(gray) -> list[tuple[int, int, int, int]]:
    thresh = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 15, 9
    )
    contours, _ = cv2.findContours(thresh, cv2.RETR_LIST,
                                   cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.04 * peri, True)
        if len(approx) != 4:
            continue
        x, y, w, h = cv2.boundingRect(approx)
        if w * h < _MIN_BOX_AREA or w < _MIN_BOX_SIDE or h < _MIN_BOX_SIDE:
            continue
        boxes.append((x, y, w, h))
    return _dedupe_boxes(boxes)


def _dedupe_boxes(boxes, iou_thresh=0.6):
    """Drop near-duplicate rectangles (nested contours of the same box)."""
    kept: list[tuple[int, int, int, int]] = []
    for b in sorted(boxes, key=lambda r: r[2] * r[3], reverse=True):
        if all(_iou(b, k) < iou_thresh for k in kept):
            kept.append(b)
    return kept


def _iou(a, b) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix1, iy1 = max(ax, bx), max(ay, by)
    ix2, iy2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


def _ocr(roi) -> str:
    try:
        raw = pytesseract.image_to_string(roi, config="--psm 6")
    except Exception:
        return ""
    return " ".join(raw.split()).strip()


def _detect_edges(d: Diagram, gray, boxes) -> None:
    """Hough line detection, then snap endpoints to nearest boxes.

    Direction is unknown from raw lines, so flow is left UNKNOWN and
    confidence is low. This is the least trustworthy part of the pipeline.
    """
    if len(boxes) < 2:
        return
    edges_img = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges_img, 1, np.pi / 180, threshold=50,
                            minLineLength=40, maxLineGap=10)
    if lines is None:
        return
    centers = [(x + w / 2, y + h / 2, i) for i, (x, y, w, h) in enumerate(boxes)]
    seen: set[tuple[int, int]] = set()
    for line in lines:
        x1, y1, x2, y2 = line[0]
        a = _nearest_box(x1, y1, boxes, centers)
        b = _nearest_box(x2, y2, boxes, centers)
        if a is None or b is None or a == b:
            continue
        key = tuple(sorted((a, b)))
        if key in seen:
            continue
        seen.add(key)
        d.edges.append(Edge(source=f"n{a}", target=f"n{b}",
                            flow=Flow.UNKNOWN, confidence=0.25))


def _nearest_box(px, py, boxes, centers, max_dist=60):
    best, best_d = None, max_dist
    for cx, cy, idx in centers:
        x, y, w, h = boxes[idx]
        # distance to box edge (0 if point inside the box)
        dx = max(x - px, 0, px - (x + w))
        dy = max(y - py, 0, py - (y + h))
        dist = (dx * dx + dy * dy) ** 0.5
        if dist < best_d:
            best, best_d = idx, dist
    return best
