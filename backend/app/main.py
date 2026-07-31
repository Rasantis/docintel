"""Vantis DocIntel — API.

Endpoints the dashboard needs, nothing else:
  POST /api/extract      upload a document, get structured fields back
  GET  /api/documents    processed documents
  GET  /api/review       fields sitting below the confidence gate
  POST /api/review/{id}  operator corrects a field (this feeds the golden set)
  GET  /api/evals        latest eval run + diff against the baseline
  GET  /api/ops          cost, latency and throughput for the Ops panel
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .evals import (
    CONFIDENCE_GATE,
    diff_against_previous,
    previous_run,
    run_evals,
    save_payload as save_eval_run,
)
from .checks import run_checks
from .extract import extract_document
from .providers import get_provider
from .schemas import DOCUMENT_TYPES

DB_PATH = os.getenv("VANTIS_DB", "vantis.db")
UPLOAD_DIR = os.getenv("VANTIS_UPLOADS", "uploads")

app = FastAPI(title="Vantis DocIntel", version="0.4.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with closing(db()) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT,
                doc_type TEXT,
                image_path TEXT,
                payload TEXT,
                model TEXT,
                latency_ms INTEGER,
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                cost_usd REAL,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS corrections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id TEXT,
                field TEXT,
                was TEXT,
                now TEXT,
                created_at TEXT
            );
            """
        )
        conn.commit()


@app.on_event("startup")
def _startup() -> None:
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    init_db()


@app.get("/api/health")
def health() -> dict[str, Any]:
    provider = get_provider()
    return {
        "status": "ok",
        "provider": getattr(provider, "name", "?"),
        "model": getattr(provider, "model", "stub"),
        "local_inference": getattr(provider, "name", "") == "ollama",
        "document_types": list(DOCUMENT_TYPES),
        "confidence_gate": CONFIDENCE_GATE,
    }


@app.post("/api/extract")
async def extract(file: UploadFile = File(...), doc_type: str = Form("invoice")) -> dict[str, Any]:
    if doc_type not in DOCUMENT_TYPES:
        raise HTTPException(400, f"unknown document type: {doc_type}")

    doc_id = uuid.uuid4().hex[:12]
    ext = os.path.splitext(file.filename or "")[1] or ".png"
    path = os.path.join(UPLOAD_DIR, f"{doc_id}{ext}")
    with open(path, "wb") as out:
        shutil.copyfileobj(file.file, out)

    try:
        result = extract_document(
            path, doc_type, get_provider(), document_id=doc_id, source_name=file.filename
        )
    except Exception as exc:  # surfacing the real error beats a generic 500 here
        raise HTTPException(502, f"extraction failed: {exc}") from exc

    payload = result.model_dump()
    payload["review_queue"] = result.review_queue
    payload["checks"] = run_checks(doc_type, payload["fields"])
    payload["image_url"] = f"/api/documents/{doc_id}/image"

    with closing(db()) as conn:
        conn.execute(
            "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                doc_id,
                file.filename,
                doc_type,
                path,
                json.dumps(payload, ensure_ascii=False),
                result.model,
                result.latency_ms,
                result.prompt_tokens,
                result.completion_tokens,
                result.cost_usd,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
    return payload


@app.get("/api/documents")
def documents() -> list[dict[str, Any]]:
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT id, filename, doc_type, payload, created_at FROM documents ORDER BY created_at DESC"
        ).fetchall()
    out = []
    for r in rows:
        payload = json.loads(r["payload"])
        out.append(
            {
                "id": r["id"],
                "filename": r["filename"],
                "doc_type": r["doc_type"],
                "created_at": r["created_at"],
                "needs_review": len(payload.get("review_queue", [])),
                "fields_total": len(payload.get("fields", {})),
                "model": payload.get("model", ""),
                "latency_ms": payload.get("latency_ms", 0),
                "status": "review" if payload.get("review_queue") else "cleared",
            }
        )
    return out


@app.get("/api/stats")
def stats() -> dict[str, Any]:
    """Counters for the queue header — all of it read from what was processed."""
    with closing(db()) as conn:
        rows = conn.execute("SELECT payload, doc_type, latency_ms FROM documents").fetchall()
        corrections = conn.execute("SELECT COUNT(*) c FROM corrections").fetchone()["c"]
    total_fields = auto = flagged = 0
    by_type: dict[str, int] = {}
    for r in rows:
        payload = json.loads(r["payload"])
        n = len(payload.get("fields", {}))
        q = len(payload.get("review_queue", []))
        total_fields += n
        flagged += q
        auto += n - q
        by_type[r["doc_type"]] = by_type.get(r["doc_type"], 0) + 1
    return {
        "documents": len(rows),
        "fields_extracted": total_fields,
        "auto_approved": auto,
        "in_review": flagged,
        "corrections": corrections,
        "by_type": by_type,
        "auto_rate": round(auto / total_fields, 3) if total_fields else 0.0,
    }


@app.get("/api/documents/{doc_id}/export")
def export_document(doc_id: str) -> dict[str, Any]:
    """The payload a downstream system would consume: values only, no UI noise."""
    with closing(db()) as conn:
        row = conn.execute(
            "SELECT payload, doc_type, filename, created_at FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "document not found")
    payload = json.loads(row["payload"])
    return {
        "document_id": doc_id,
        "document_type": row["doc_type"],
        "source_file": row["filename"],
        "processed_at": row["created_at"],
        "fields": {k: v.get("value") for k, v in payload.get("fields", {}).items()},
        "requires_review": payload.get("review_queue", []),
    }


@app.get("/api/documents/{doc_id}/history")
def document_history(doc_id: str) -> list[dict[str, Any]]:
    """Audit trail: extraction, then every correction a person made."""
    with closing(db()) as conn:
        doc = conn.execute(
            "SELECT model, latency_ms, created_at, payload FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()
        if not doc:
            raise HTTPException(404, "document not found")
        corr = conn.execute(
            "SELECT field, was, now, created_at FROM corrections WHERE document_id = ? ORDER BY id",
            (doc_id,),
        ).fetchall()
    payload = json.loads(doc["payload"])
    events = [
        {
            "at": doc["created_at"],
            "actor": doc["model"],
            "kind": "extracted",
            "detail": f"{len(payload.get('fields', {}))} fields · {doc['latency_ms']}ms",
        }
    ]
    flagged = len(payload.get("review_queue", []))
    if flagged:
        events.append(
            {"at": doc["created_at"], "actor": "confidence gate", "kind": "flagged",
             "detail": f"{flagged} field(s) below {CONFIDENCE_GATE}"}
        )
    for c in corr:
        events.append(
            {"at": c["created_at"], "actor": "operator", "kind": "corrected",
             "detail": f"{c['field']}: {c['was'] or '—'} → {c['now']}"}
        )
    return events


@app.get("/api/documents/{doc_id}")
def document(doc_id: str) -> dict[str, Any]:
    with closing(db()) as conn:
        row = conn.execute("SELECT payload FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not row:
        raise HTTPException(404, "document not found")
    return json.loads(row["payload"])


@app.get("/api/documents/{doc_id}/image")
def document_image(doc_id: str) -> FileResponse:
    with closing(db()) as conn:
        row = conn.execute("SELECT image_path FROM documents WHERE id = ?", (doc_id,)).fetchone()
    if not row or not os.path.exists(row["image_path"]):
        raise HTTPException(404, "image not found")
    return FileResponse(row["image_path"])


@app.get("/api/review")
def review_queue() -> list[dict[str, Any]]:
    """Everything the gate held back, oldest first — this is the operator's inbox."""
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT id, filename, doc_type, payload, created_at FROM documents ORDER BY created_at"
        ).fetchall()
    items = []
    for r in rows:
        payload = json.loads(r["payload"])
        for name in payload.get("review_queue", []):
            f = payload["fields"][name]
            items.append(
                {
                    "document_id": r["id"],
                    "filename": r["filename"],
                    "doc_type": r["doc_type"],
                    "field": name,
                    "value": f.get("value"),
                    "confidence": f.get("confidence"),
                    "box": f.get("box"),
                    "created_at": r["created_at"],
                }
            )
    return items


@app.post("/api/review/{doc_id}")
def correct(doc_id: str, field: str = Form(...), value: str = Form(...)) -> dict[str, Any]:
    """An operator correction is the cheapest labelled data there is — it goes
    straight into the corrections table, which is what the golden set grows from."""
    with closing(db()) as conn:
        row = conn.execute("SELECT payload FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if not row:
            raise HTTPException(404, "document not found")
        payload = json.loads(row["payload"])
        if field not in payload.get("fields", {}):
            raise HTTPException(400, f"unknown field: {field}")

        was = payload["fields"][field].get("value")
        payload["fields"][field]["value"] = value
        payload["fields"][field]["confidence"] = 1.0  # a human said so
        payload["review_queue"] = [f for f in payload.get("review_queue", []) if f != field]

        conn.execute("UPDATE documents SET payload = ? WHERE id = ?", (json.dumps(payload, ensure_ascii=False), doc_id))
        conn.execute(
            "INSERT INTO corrections (document_id, field, was, now, created_at) VALUES (?,?,?,?,?)",
            (doc_id, field, was, value, datetime.now(timezone.utc).isoformat(timespec="seconds")),
        )
        conn.commit()
    return payload


@app.get("/api/evals")
def evals() -> dict[str, Any]:
    """Return the last saved run.

    Reading the stored report is instant; running the suite against a local model
    takes minutes. Opening a tab should never block on inference — the operator
    asks for a fresh run explicitly.
    """
    prev = previous_run()
    if not prev:
        raise HTTPException(404, "no eval run yet — POST /api/evals/run or use the CLI")
    return {"run": prev, "diff": prev.get("diff", {"baseline": None, "passed": True}), "cached": True}


@app.post("/api/evals/run")
def evals_run() -> dict[str, Any]:
    """Run the suite now and diff it against the stored baseline."""
    run = run_evals()
    prev = previous_run()
    diff = diff_against_previous(run, prev)
    payload = run.to_dict()
    payload["diff"] = diff
    save_eval_run(payload)
    return {"run": payload, "diff": diff, "cached": False}


@app.get("/api/ops")
def ops() -> dict[str, Any]:
    with closing(db()) as conn:
        rows = conn.execute(
            "SELECT latency_ms, prompt_tokens, completion_tokens, cost_usd, model FROM documents"
        ).fetchall()
        corrections = conn.execute("SELECT COUNT(*) c FROM corrections").fetchone()["c"]
    if not rows:
        return {"documents": 0, "corrections": corrections}
    lat = sorted(r["latency_ms"] for r in rows)
    return {
        "documents": len(rows),
        "corrections": corrections,
        "model": rows[-1]["model"],
        "p50_latency_ms": lat[len(lat) // 2],
        "p95_latency_ms": lat[min(len(lat) - 1, int(len(lat) * 0.95))],
        "avg_prompt_tokens": round(sum(r["prompt_tokens"] for r in rows) / len(rows)),
        "avg_completion_tokens": round(sum(r["completion_tokens"] for r in rows) / len(rows)),
        # local inference costs nothing per document; we track what a hosted API
        # would have charged so the trade-off is explicit instead of hand-waved
        "hosted_equivalent_usd": round(sum(r["cost_usd"] for r in rows), 4),
        "actual_cost_usd": 0.0,
    }
