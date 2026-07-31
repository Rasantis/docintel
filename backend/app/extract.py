"""The extraction pipeline.

Flow: document -> page image -> VLM with a schema-derived prompt -> JSON ->
Pydantic validation -> confidence gate -> review queue.

Two decisions worth calling out:

1. The prompt is generated FROM the Pydantic schema, not hand-written per
   document type. Adding a field to the model changes the prompt, the validation
   and the eval set at once — there is no second place to keep in sync.

2. The model is asked for a bounding box per field. That is what turns the output
   from "trust me" into "here is where I read it", which is the difference
   between a demo and something an operator will actually approve.
"""
from __future__ import annotations

import os
import uuid
from typing import Any

from .anchor import locate
from .providers import ModelResponse, VisionProvider, encode_image, parse_json_block
from .schemas import DOCUMENT_TYPES, Box, ExtractionResult, Field_, LineItem, field_names

# Local inference has no per-token bill. Keeping the rate here (instead of 0)
# means the Ops panel can also price what the same volume would cost on a hosted
# API — the number that actually matters when you pitch local-first.
HOSTED_RATE_PER_1K = {"prompt": 0.00015, "completion": 0.0006}


# Fields the eval caught the model getting wrong for a structural reason, not a
# reading one. The first eval run against qwen2.5vl:3b returned the letterhead
# ("VANTIS CREDIT") as employer_name on every payslip, at confidence 1.0 — the
# model grabbed the most prominent name on the page instead of the semantically
# correct one. On a lending file that is not a typo: it swaps the applicant's
# employer for the lender and the income check is void.
FIELD_HINTS: dict[str, str] = {
    "employer_name": (
        "the company that EMPLOYS the person and pays this salary — never the "
        "letterhead, logo or brand of whoever issued or processed the document"
    ),
    "employee_name": "the person being paid, not a company",
    "vendor_name": "who is charging (the supplier), not who is being billed",
    "bill_to": "who has to pay this invoice, not the supplier",
}


def build_prompt(doc_type: str) -> str:
    """Derive the instruction from the schema so they can never drift apart."""
    names = field_names(doc_type)
    fields_spec = ",\n    ".join(
        f'"{n}": {{"value": "<text exactly as printed, or null>", '
        f'"confidence": <0.0-1.0>, "box": {{"x":<0-1>,"y":<0-1>,"w":<0-1>,"h":<0-1>}}}}'
        for n in names
    )
    line_items = ""
    if doc_type == "invoice":
        line_items = (
            ',\n  "line_items": [{"description": {...}, "quantity": {...}, '
            '"unit_price": {...}, "total": {...}}]'
        )
    hints = "\n".join(f"- {n}: {FIELD_HINTS[n]}" for n in names if n in FIELD_HINTS)
    hint_block = f"\n\nWhat these fields mean:\n{hints}" if hints else ""

    return f"""You are reading a {doc_type.replace('_', ' ')} and returning structured data.

Rules:
- Copy values EXACTLY as printed. Do not reformat dates, do not round numbers.
- If a field is not present in the document, set value to null and confidence to 0.
- confidence is how sure you are that YOU read the right value: 1.0 when the label
  and the value are unambiguous, lower when the layout forced you to guess.
- Lower the confidence when you had to infer which text belongs to a field. Being
  wrong at high confidence is worse than being unsure: an unsure field gets a human,
  a confidently wrong one does not.
- Read the value only. You are not asked where it is on the page.{hint_block}

Return ONLY this JSON:
{{
  "fields": {{
    {fields_spec}
  }}{line_items}
}}"""


def _plausible(box: Box) -> bool:
    """A box that covers the whole page, or nothing, points at nothing useful."""
    area = box.w * box.h
    return 0.0001 < area < 0.5 and box.w > 0.005 and box.h > 0.002


def _image_size(path: str) -> tuple[int, int] | None:
    try:
        from PIL import Image

        return Image.open(path).size
    except Exception:
        return None


def _coerce_field(raw: Any, size: tuple[int, int] | None = None) -> Field_:
    """Models return fields in three or four different shapes. Accept them all."""
    if raw is None:
        return Field_(value=None, confidence=0.0)
    if isinstance(raw, (str, int, float)):
        # bare value, no metadata: trust it less
        return Field_(value=str(raw), confidence=0.6)
    if isinstance(raw, dict):
        box = None
        b = raw.get("box") or raw.get("bbox")
        if isinstance(b, dict) and all(k in b for k in ("x", "y", "w", "h")):
            try:
                vals = {k: float(b[k]) for k in ("x", "y", "w", "h")}
                # The prompt asks for 0-1, and the model answers in pixels about
                # half the time. Clamping would put every box in the corner, so
                # detect the unit and convert instead of trusting the instruction.
                if size and max(vals.values()) > 1.5:
                    width, height = size
                    vals = {
                        "x": vals["x"] / width, "y": vals["y"] / height,
                        "w": vals["w"] / width, "h": vals["h"] / height,
                    }
                box = Box(
                    page=int(b.get("page", 0)),
                    x=max(0.0, min(1.0, vals["x"])),
                    y=max(0.0, min(1.0, vals["y"])),
                    w=max(0.0, min(1.0, vals["w"])),
                    h=max(0.0, min(1.0, vals["h"])),
                )
            except (TypeError, ValueError, ZeroDivisionError):
                box = None
        value = raw.get("value")
        try:
            conf = float(raw.get("confidence", 0.0))
        except (TypeError, ValueError):
            conf = 0.0
        return Field_(
            value=None if value in ("", None) else str(value),
            confidence=max(0.0, min(1.0, conf)),
            box=box,
            source_text=raw.get("source_text"),
        )
    return Field_(value=None, confidence=0.0)


def _coerce_line_items(raw: Any, size: tuple[int, int] | None = None) -> list[LineItem]:
    if not isinstance(raw, list):
        return []
    items: list[LineItem] = []
    for row in raw[:50]:
        if not isinstance(row, dict):
            continue
        try:
            items.append(
                LineItem(
                    description=_coerce_field(row.get("description"), size),
                    quantity=_coerce_field(row.get("quantity"), size),
                    unit_price=_coerce_field(row.get("unit_price"), size),
                    total=_coerce_field(row.get("total"), size),
                )
            )
        except Exception:
            continue
    return items


def extract_document(
    image_path: str,
    doc_type: str,
    provider: VisionProvider,
    document_id: str | None = None,
    source_name: str | None = None,
) -> ExtractionResult:
    """`source_name` is the original filename: uploads are stored under a
    generated id, and the stub provider needs the original name to find the
    matching fixture."""
    if doc_type not in DOCUMENT_TYPES:
        raise ValueError(f"unknown document type: {doc_type}")

    document_id = document_id or uuid.uuid4().hex[:12]

    # the stub provider answers per-document; harmless for real providers
    if hasattr(provider, "for_document"):
        stem = os.path.splitext(os.path.basename(source_name or image_path))[0]
        provider = provider.for_document(stem)  # type: ignore[assignment]

    response: ModelResponse = provider.extract(encode_image(image_path), build_prompt(doc_type))
    payload = parse_json_block(response.text)

    size = _image_size(image_path)
    raw_fields = payload.get("fields", payload)
    fields = {name: _coerce_field(raw_fields.get(name), size) for name in field_names(doc_type)}

    # The model extracts the value; OCR decides where that value actually is.
    # Asking a 3B VLM for coordinates produced boxes that were confidently off by
    # a line, which is worse than showing none — the overlay is supposed to be
    # evidence, and evidence that points at the wrong text is just a lie.
    for name, f in fields.items():
        found = locate(f.value, image_path)
        if found:
            f.box = Box(**found)
        elif f.box is not None and not _plausible(f.box):
            f.box = None

    cost = (
        response.prompt_tokens / 1000 * HOSTED_RATE_PER_1K["prompt"]
        + response.completion_tokens / 1000 * HOSTED_RATE_PER_1K["completion"]
    )

    return ExtractionResult(
        document_id=document_id,
        document_type=doc_type,
        fields=fields,
        line_items=_coerce_line_items(payload.get("line_items"), size),
        model=response.model,
        latency_ms=response.latency_ms,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        cost_usd=round(cost, 6),
    )
