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

from .providers import ModelResponse, VisionProvider, encode_image, parse_json_block
from .schemas import DOCUMENT_TYPES, Box, ExtractionResult, Field_, LineItem, field_names

# Local inference has no per-token bill. Keeping the rate here (instead of 0)
# means the Ops panel can also price what the same volume would cost on a hosted
# API — the number that actually matters when you pitch local-first.
HOSTED_RATE_PER_1K = {"prompt": 0.00015, "completion": 0.0006}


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
    return f"""You are reading a {doc_type.replace('_', ' ')} and returning structured data.

Rules:
- Copy values EXACTLY as printed. Do not reformat dates, do not round numbers.
- If a field is not present in the document, set value to null and confidence to 0.
- confidence is how sure you are that YOU read the right value: 1.0 when the label
  and the value are unambiguous, lower when the layout forced you to guess.
- box is the normalised location (0-1, origin top-left) of the VALUE on the page.

Return ONLY this JSON:
{{
  "fields": {{
    {fields_spec}
  }}{line_items}
}}"""


def _coerce_field(raw: Any) -> Field_:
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
                box = Box(
                    page=int(b.get("page", 0)),
                    x=max(0.0, min(1.0, float(b["x"]))),
                    y=max(0.0, min(1.0, float(b["y"]))),
                    w=max(0.0, min(1.0, float(b["w"]))),
                    h=max(0.0, min(1.0, float(b["h"]))),
                )
            except (TypeError, ValueError):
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


def _coerce_line_items(raw: Any) -> list[LineItem]:
    if not isinstance(raw, list):
        return []
    items: list[LineItem] = []
    for row in raw[:50]:
        if not isinstance(row, dict):
            continue
        try:
            items.append(
                LineItem(
                    description=_coerce_field(row.get("description")),
                    quantity=_coerce_field(row.get("quantity")),
                    unit_price=_coerce_field(row.get("unit_price")),
                    total=_coerce_field(row.get("total")),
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

    raw_fields = payload.get("fields", payload)
    fields = {name: _coerce_field(raw_fields.get(name)) for name in field_names(doc_type)}

    cost = (
        response.prompt_tokens / 1000 * HOSTED_RATE_PER_1K["prompt"]
        + response.completion_tokens / 1000 * HOSTED_RATE_PER_1K["completion"]
    )

    return ExtractionResult(
        document_id=document_id,
        document_type=doc_type,
        fields=fields,
        line_items=_coerce_line_items(payload.get("line_items")),
        model=response.model,
        latency_ms=response.latency_ms,
        prompt_tokens=response.prompt_tokens,
        completion_tokens=response.completion_tokens,
        cost_usd=round(cost, 6),
    )
