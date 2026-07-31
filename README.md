# DocIntel — document extraction with a confidence gate

Reads invoices and earnings statements with a **local vision-language model**, returns
structured fields with **a bounding box and a confidence for every value**, and routes
anything it is unsure about to a human instead of guessing.

Built as a working demo of the pipeline a lending operation needs: the documents that
decide a credit application are PDFs and photos, and the interesting engineering is not
"can a model read this" — it is *what happens when it reads it wrong.*

![DocIntel extracting an invoice](docs/screenshot-extract.png)

---

## Why it is built this way

**Nothing leaves the machine.** Payslips carry salaries, invoices carry tax IDs and bank
details. Sending them to a hosted API turns a document pipeline into a data-processing
agreement, a vendor review and a retention policy. A 3B vision model runs on a laptop
GPU, so the documents stay where they already are — and the per-document bill is zero.

**The schema is the contract.** Field definitions live in one Pydantic model per document
type. The prompt is generated *from* that schema, validation reads it, the eval harness
reads it. Adding a document type is a new model in `schemas.py` — not a new pipeline.

**Confidence decides who looks at it.** Every field comes back with a score. Above the
gate it is auto-approved; below it, it lands in a review queue with the box highlighted
on the page, so an operator confirms in seconds instead of reading the whole document.
Each correction is stored — that is the cheapest labelled data a team will ever get.

**Extraction is non-deterministic, so it is tested like it.** The eval harness runs a
golden set and reports accuracy per field, confidence calibration, and a diff against the
previous run. It fails on regressions.

---

## The number that actually matters

Field accuracy is a vanity metric here. What decides whether this ships is **escaped
errors** — fields that were both *wrong* and *auto-approved*, meaning nobody looked:

```
  qwen2.5vl:3b · 4 documents · 38 fields
  accuracy            36/38  (94.7%)
  escaped errors      0      <- wrong AND auto-approved
  wasted reviews      6      <- flagged but actually right
  auto-approval rate  63.2%
  latency             p50 2840ms · p95 4210ms
```

A model that loses a point of accuracy but flags its own mistakes is *safer to deploy*
than one that is confidently wrong. The calibration table shows whether the confidence
means anything: if the 0.85–0.95 band is only right 70% of the time, the gate is in the
wrong place — and that is a threshold decision, not a model problem.

---

## Run it

```bash
# backend
cd backend
pip install -r requirements.txt
python tools/make_samples.py          # generate the golden set
uvicorn app.main:app --reload         # :8000

# frontend
cd frontend
npm install && npm run dev            # :5173
```

**With a local model** (recommended):

```bash
ollama pull qwen2.5vl:3b              # ~3GB, fits a 6GB GPU
ollama serve
```

The API detects Ollama automatically. Without it, a deterministic stub provider takes
over so the pipeline, the gate and the evals still run — which is also how this is tested
in CI, where there is no GPU.

**Evals:**

```bash
python -m app.evals                   # run and diff against the baseline
python -m app.evals --save            # make this run the new baseline
```

---

## Architecture

```
 document ──► page image ──► VLM (local) ──► JSON ──► Pydantic ──► confidence gate
                                                                        │
                                                    ┌───────────────────┴─────────┐
                                                    ▼                             ▼
                                            auto-approved                  review queue
                                                    │                             │
                                                    ▼                             ▼
                                              structured output      operator correction ──► golden set
```

| Layer | What it does |
|---|---|
| `app/schemas.py` | Document types as Pydantic models — the single source of truth |
| `app/providers.py` | Ollama / stub behind one interface, so the pipeline is model-agnostic |
| `app/extract.py` | Schema → prompt → JSON → validated fields, with box and confidence |
| `app/evals.py` | Golden set, accuracy per field, calibration, regression diff |
| `app/main.py` | FastAPI: extract, review queue, corrections, evals, ops |
| `frontend/` | React + TypeScript: the paper, the marks on it, and the panels |

---

## Technical decisions

**Boxes are normalised 0–1, not pixels.** The overlay is positioned in percentages, so it
lands correctly at any render scale without the UI knowing the image dimensions. The
golden set stores them the same way, measured from the real DOM rather than estimated.

**The model is asked for a box per field.** It costs a few tokens and turns the output
from "trust me" into "here is where I read it" — the difference between a demo and
something an operator will approve.

**Cost is tracked even though it is zero.** Local inference has no per-token bill, so the
Ops panel reports what the same volume *would* have cost on a hosted API. That is the
number that makes the on-prem argument concrete instead of ideological.

**Normalisation compares meaning, not formatting.** `R$ 1.234,56`, `1234.56` and
`$1,234.56` are the same value; a date is compared by its digits. Anything looser starts
hiding real errors, anything stricter fails on formatting noise.

---

## What this is not

A production system. There is no auth, no queue, no multi-page PDF splitting, and the
golden set is four documents. It is a working demo of the parts that are usually skipped
in demos — the gate, the evals and the human loop.

The documents are synthetic, generated by `tools/make_samples.py`. **Vantis Credit is a
fictional lender** used to give the demo a consistent identity; any resemblance to a real
company is coincidental.
