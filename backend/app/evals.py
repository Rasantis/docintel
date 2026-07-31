"""Evaluation harness.

Extraction is non-deterministic: the same document, the same prompt and the same
model can disagree between runs. So "it worked when I tried it" is not a result —
you need a golden set, a comparison that tolerates formatting noise but not
factual noise, and a diff against the previous run before anything ships.

Three things this measures:

- field accuracy  — did we read the right value, per field
- confidence calibration — when the model says 0.95, is it right 95% of the time?
  A model that is confidently wrong is worse than one that admits doubt, because
  the confidence gate is what decides who reviews it.
- gate behaviour — of the fields we auto-approved, how many were actually wrong
  (escaped errors), and of the ones we flagged, how many were fine (wasted review)

Run:  python -m app.evals            (compare against the last saved run)
      python -m app.evals --save     (make this the new baseline)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from .extract import extract_document
from .providers import get_provider
from .schemas import field_names

SAMPLES_DIR = os.getenv("VANTIS_SAMPLES", "samples")
RUNS_DIR = os.getenv("VANTIS_RUNS", "eval_runs")
CONFIDENCE_GATE = 0.85


def normalise(value: str | None) -> str:
    """Compare what the value MEANS, not how it was typed.

    R$ 1.234,56 / 1234.56 / $1,234.56 all collapse to the same thing; a date is
    compared by its digits. Anything looser than this starts hiding real errors.
    """
    if value is None:
        return ""
    v = str(value).strip().lower()
    v = re.sub(r"[\s ]+", " ", v)
    # money / numbers: keep digits and the decimal separator
    if re.search(r"\d", v) and re.search(r"[.,]\d{2}\b|[$€£r]|\d{2}[/-]\d{2}", v):
        digits = re.sub(r"[^\d]", "", v)
        return digits.lstrip("0") or "0"
    return re.sub(r"[^\w\s]", "", v)


@dataclass
class FieldOutcome:
    document: str
    field: str
    expected: str | None
    got: str | None
    correct: bool
    confidence: float
    auto_approved: bool

    @property
    def escaped_error(self) -> bool:
        """Wrong AND auto-approved — the only failure that reaches a customer."""
        return self.auto_approved and not self.correct

    @property
    def wasted_review(self) -> bool:
        return not self.auto_approved and self.correct


@dataclass
class EvalRun:
    started_at: str
    provider: str
    model: str
    outcomes: list[FieldOutcome] = field(default_factory=list)
    latencies_ms: list[int] = field(default_factory=list)
    cost_usd: float = 0.0

    # ---- headline numbers -------------------------------------------------
    @property
    def total(self) -> int:
        return len(self.outcomes)

    @property
    def correct(self) -> int:
        return sum(o.correct for o in self.outcomes)

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0

    @property
    def escaped_errors(self) -> int:
        return sum(o.escaped_error for o in self.outcomes)

    @property
    def wasted_reviews(self) -> int:
        return sum(o.wasted_review for o in self.outcomes)

    @property
    def auto_approval_rate(self) -> float:
        return sum(o.auto_approved for o in self.outcomes) / self.total if self.total else 0.0

    @property
    def p50_latency(self) -> int:
        return int(statistics.median(self.latencies_ms)) if self.latencies_ms else 0

    @property
    def p95_latency(self) -> int:
        if not self.latencies_ms:
            return 0
        s = sorted(self.latencies_ms)
        return s[min(len(s) - 1, int(len(s) * 0.95))]

    def calibration(self) -> list[dict[str, Any]]:
        """Accuracy per confidence band — is the model's self-assessment honest?"""
        bands = [(0.0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 0.95), (0.95, 1.01)]
        out = []
        for lo, hi in bands:
            sel = [o for o in self.outcomes if lo <= o.confidence < hi]
            if not sel:
                continue
            out.append(
                {
                    "band": f"{lo:.2f}-{min(hi, 1.0):.2f}",
                    "n": len(sel),
                    "accuracy": round(sum(o.correct for o in sel) / len(sel), 3),
                    "mean_confidence": round(statistics.mean(o.confidence for o in sel), 3),
                }
            )
        return out

    def by_field(self) -> dict[str, float]:
        acc: dict[str, list[bool]] = {}
        for o in self.outcomes:
            acc.setdefault(o.field, []).append(o.correct)
        return {k: round(sum(v) / len(v), 3) for k, v in sorted(acc.items())}

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at,
            "provider": self.provider,
            "model": self.model,
            "summary": {
                "documents": len({o.document for o in self.outcomes}),
                "fields": self.total,
                "correct": self.correct,
                "accuracy": round(self.accuracy, 4),
                "escaped_errors": self.escaped_errors,
                "wasted_reviews": self.wasted_reviews,
                "auto_approval_rate": round(self.auto_approval_rate, 4),
                "p50_latency_ms": self.p50_latency,
                "p95_latency_ms": self.p95_latency,
                "cost_usd": round(self.cost_usd, 6),
            },
            "by_field": self.by_field(),
            "calibration": self.calibration(),
            "outcomes": [asdict(o) for o in self.outcomes],
        }


def load_golden_set() -> list[tuple[str, str, dict]]:
    """Each sample is <name>.png plus <name>.expected.json with the true values."""
    items: list[tuple[str, str, dict]] = []
    if not os.path.isdir(SAMPLES_DIR):
        return items
    for fn in sorted(os.listdir(SAMPLES_DIR)):
        if not fn.endswith(".expected.json"):
            continue
        name = fn[: -len(".expected.json")]
        image = next(
            (
                os.path.join(SAMPLES_DIR, name + ext)
                for ext in (".png", ".jpg", ".jpeg")
                if os.path.exists(os.path.join(SAMPLES_DIR, name + ext))
            ),
            None,
        )
        if not image:
            continue
        with open(os.path.join(SAMPLES_DIR, fn), encoding="utf-8") as fh:
            truth = json.load(fh)
        items.append((name, image, truth))
    return items


def run_evals(provider_name: str | None = None) -> EvalRun:
    provider = get_provider(provider_name)
    run = EvalRun(
        started_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        provider=getattr(provider, "name", "?"),
        model=getattr(provider, "model", getattr(provider, "name", "?")),
    )

    for name, image, truth in load_golden_set():
        doc_type = truth.get("document_type", "invoice")
        result = extract_document(image, doc_type, provider, document_id=name)
        run.latencies_ms.append(result.latency_ms)
        run.cost_usd += result.cost_usd

        expected_fields = truth.get("fields", {})
        for fname in field_names(doc_type):
            exp_raw = expected_fields.get(fname)
            expected = exp_raw.get("value") if isinstance(exp_raw, dict) else exp_raw
            got_field = result.fields.get(fname)
            got = got_field.value if got_field else None
            conf = got_field.confidence if got_field else 0.0
            run.outcomes.append(
                FieldOutcome(
                    document=name,
                    field=fname,
                    expected=expected,
                    got=got,
                    correct=normalise(expected) == normalise(got),
                    confidence=conf,
                    auto_approved=conf >= CONFIDENCE_GATE,
                )
            )
    return run


def previous_run() -> dict | None:
    if not os.path.isdir(RUNS_DIR):
        return None
    runs = sorted(f for f in os.listdir(RUNS_DIR) if f.endswith(".json"))
    if not runs:
        return None
    with open(os.path.join(RUNS_DIR, runs[-1]), encoding="utf-8") as fh:
        return json.load(fh)


def save_payload(payload: dict) -> str:
    """Persist an already-serialised run (used by the API, which adds the diff)."""
    os.makedirs(RUNS_DIR, exist_ok=True)
    stamp = str(payload.get("started_at", "")).replace(":", "").replace("-", "") or "run"
    path = os.path.join(RUNS_DIR, f"{stamp}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    return path


def save_run(run: EvalRun) -> str:
    os.makedirs(RUNS_DIR, exist_ok=True)
    stamp = run.started_at.replace(":", "").replace("-", "")
    path = os.path.join(RUNS_DIR, f"{stamp}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(run.to_dict(), fh, indent=2, ensure_ascii=False)
    return path


def diff_against_previous(run: EvalRun, prev: dict | None) -> dict[str, Any]:
    """Regression gate: what got better, what got worse, per field."""
    if not prev:
        return {"baseline": None}
    prev_by_field = prev.get("by_field", {})
    now_by_field = run.by_field()
    regressions = {
        k: {"before": prev_by_field[k], "after": now_by_field[k]}
        for k in now_by_field
        if k in prev_by_field and now_by_field[k] < prev_by_field[k] - 1e-9
    }
    improvements = {
        k: {"before": prev_by_field[k], "after": now_by_field[k]}
        for k in now_by_field
        if k in prev_by_field and now_by_field[k] > prev_by_field[k] + 1e-9
    }
    return {
        "baseline": prev.get("started_at"),
        "accuracy_before": prev.get("summary", {}).get("accuracy"),
        "accuracy_after": round(run.accuracy, 4),
        "regressions": regressions,
        "improvements": improvements,
        "passed": not regressions,
    }


def main() -> int:
    # Windows consoles default to cp1252 and blow up on the bar characters below.
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="Run the extraction eval suite")
    ap.add_argument("--save", action="store_true", help="save this run as the new baseline")
    ap.add_argument("--provider", default=None, help="ollama | stub | auto")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    args = ap.parse_args()

    run = run_evals(args.provider)
    prev = previous_run()
    diff = diff_against_previous(run, prev)

    if args.json:
        print(json.dumps({"run": run.to_dict(), "diff": diff}, indent=2, ensure_ascii=False))
    else:
        s = run.to_dict()["summary"]
        print(f"\n  {run.model} · {s['documents']} documents · {s['fields']} fields")
        print(f"  accuracy            {s['correct']}/{s['fields']}  ({s['accuracy']:.1%})")
        print(f"  escaped errors      {s['escaped_errors']}   (wrong AND auto-approved)")
        print(f"  wasted reviews      {s['wasted_reviews']}   (flagged but actually right)")
        print(f"  auto-approval rate  {s['auto_approval_rate']:.1%}")
        print(f"  latency             p50 {s['p50_latency_ms']}ms · p95 {s['p95_latency_ms']}ms")
        print("\n  per field:")
        for k, v in run.by_field().items():
            bar = "█" * int(v * 20)
            print(f"    {k:<22} {v:>6.1%} {bar}")
        print("\n  calibration (does confidence mean anything?):")
        for band in run.calibration():
            print(
                f"    conf {band['band']:<12} n={band['n']:<4} actual accuracy {band['accuracy']:.1%}"
            )
        if diff.get("baseline"):
            print(f"\n  vs baseline {diff['baseline']}: "
                  f"{diff['accuracy_before']:.1%} -> {diff['accuracy_after']:.1%}")
            for k, d in diff["regressions"].items():
                print(f"    REGRESSION  {k}: {d['before']:.1%} -> {d['after']:.1%}")
            for k, d in diff["improvements"].items():
                print(f"    improved    {k}: {d['before']:.1%} -> {d['after']:.1%}")
            print(f"  gate: {'PASS' if diff['passed'] else 'FAIL — regressions above'}")
        print()

    if args.save:
        print(f"  saved baseline -> {save_run(run)}\n")

    return 0 if diff.get("passed", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
