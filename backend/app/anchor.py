"""Locating the value on the page.

The first version asked the vision-language model for a bounding box per field.
It answered — confidently, and in the wrong place. A 3B model reads text well and
grounds it badly: the value came back correct while the box drifted a line down
or a column across, which is worse than no box at all, because the operator is
being shown "evidence" that points at the wrong thing.

So the model no longer decides where anything is. It extracts the *value*; OCR
finds *where that value appears*, deterministically. Two systems, each doing the
part it is actually good at.

The matching is fuzzy on purpose: OCR splits "USD 6,694.59" across tokens, drops
punctuation, and reads 0/O and 1/l interchangeably. Comparing normalised digits
and letters recovers those cases without matching things that merely look similar.
"""
from __future__ import annotations

import functools
import re
from typing import Any

_OCR = None


def _ocr():
    global _OCR
    if _OCR is None:
        from rapidocr_onnxruntime import RapidOCR

        _OCR = RapidOCR()
    return _OCR


def _key(text: str) -> str:
    """Collapse a string to what OCR can be trusted to agree on."""
    t = str(text).lower()
    t = t.replace("o", "0").replace("l", "1").replace("i", "1")
    return re.sub(r"[^a-z0-9]", "", t)


@functools.lru_cache(maxsize=32)
def read_page(image_path: str) -> tuple[tuple[str, float, float, float, float], ...]:
    """OCR the page once and cache it: (text, x, y, w, h), normalised 0-1."""
    try:
        result, _ = _ocr()(image_path)
    except Exception:
        return ()
    if not result:
        return ()

    from PIL import Image

    width, height = Image.open(image_path).size
    out = []
    for box, text, _conf in result:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        out.append(
            (
                str(text),
                min(xs) / width,
                min(ys) / height,
                (max(xs) - min(xs)) / width,
                (max(ys) - min(ys)) / height,
            )
        )
    return tuple(out)


def locate(value: str | None, image_path: str) -> dict[str, Any] | None:
    """Find where `value` sits on the page. Returns a normalised box, or None.

    None is the honest answer when the value cannot be found: the UI then shows
    the field without a box instead of pointing somewhere plausible and wrong.
    """
    if not value or not str(value).strip():
        return None
    lines = read_page(image_path)
    if not lines:
        return None

    target = _key(value)
    if not target:
        return None

    # 1. a line that contains the value (or is contained by it — OCR often
    #    splits a long value across two boxes)
    for text, x, y, w, h in lines:
        k = _key(text)
        if not k:
            continue
        if target == k or (len(target) >= 4 and target in k):
            return {"page": 0, "x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}

    # 2. the value spans several boxes: merge the ones that make it up, as long
    #    as they sit on the same line
    parts = [(t, x, y, w, h) for t, x, y, w, h in lines if _key(t) and _key(t) in target]
    if parts:
        parts.sort(key=lambda p: p[1])
        row = [parts[0]]
        for p in parts[1:]:
            if abs(p[2] - row[0][2]) < 0.02:  # same line
                row.append(p)
        if "".join(_key(p[0]) for p in row) and len(row) > 1:
            x0 = min(p[1] for p in row)
            y0 = min(p[2] for p in row)
            x1 = max(p[1] + p[3] for p in row)
            y1 = max(p[2] + p[4] for p in row)
            return {"page": 0, "x": round(x0, 4), "y": round(y0, 4),
                    "w": round(x1 - x0, 4), "h": round(y1 - y0, 4)}

    # 3. longest common substring against each line — catches OCR noise inside
    #    an otherwise correct read
    best, best_score = None, 0.0
    for text, x, y, w, h in lines:
        k = _key(text)
        if len(k) < 3:
            continue
        overlap = sum(1 for c in set(target) if c in k)
        score = overlap / max(len(set(target)), 1)
        if score > best_score and score >= 0.75 and abs(len(k) - len(target)) <= 6:
            best_score = score
            best = {"page": 0, "x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}
    return best
