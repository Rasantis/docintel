# DocIntel — document extraction with a confidence gate

Reads invoices and earnings statements with a **local vision-language model**, returns
structured fields with **a bounding box and a confidence for every value**, and routes
anything it is unsure about to a human instead of guessing.

**The problem:** every credit application arrives as documents — payslips, invoices, bank
statements. Someone opens each one, types the numbers into a system, and checks they make
sense. It is slow, it is the least interesting job in the building, and it is where
mistakes enter the file.

**What this does:** reads the document, returns every field with the evidence of where it
was read, decides on its own only when it is confident, and hands the rest to a person.
Then it checks the numbers against each other — because a total that disagrees with its
own subtotal is wrong no matter how certain the model was.

The interesting engineering here is not "can a model read this". It is *what happens when
it reads it wrong.*

![DocIntel walking a document, the eval report and the ops panel](docs/demo.gif)

*Recorded by `tools/record_demo.py` — scripted, so the same run reproduces the same video.*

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
errors** — fields that were both *wrong* and *auto-approved*, meaning nobody looked.

Real output, `qwen2.5vl:3b` on an RTX 3050 6GB:

```
  qwen2.5vl:3b · 4 documents · 38 fields
  accuracy            36/38  (94.7%)
  escaped errors      2      <- wrong AND auto-approved
  wasted reviews      0
  auto-approval rate  100.0%
  latency             p50 31604ms · p95 42261ms

  calibration (does confidence mean anything?)
    conf 0.95-1.00   n=38   actual accuracy 94.7%    <- 5 points of overconfidence
```

**94.7% accuracy, and the gate caught nothing.** The model returned ≥0.95 on every
single field, so a threshold of 0.85 never fired — the two errors went straight through
as if they were certain.

### What the harness found

Both escaped errors were the same failure, on both payslips:

| Field | Expected | Model returned | Confidence |
|---|---|---|---|
| `employer_name` | Cascade Logistics Group | **VANTIS CREDIT LENDING OPERATIONS** | 1.00 |

It read the **letterhead** — the lender's own logo — instead of the employer that pays
the applicant. On an income verification that is not a typo: it swaps the applicant's
employer for the lender, and the check is void. At confidence 1.0, with a human review
queue right there, nobody would ever have looked at it.

That is the whole argument for measuring this. Accuracy said 94.7% and would have shipped.

Two things came out of that run, both in the code:

- **A semantic hint per ambiguous field** (`FIELD_HINTS` in `extract.py`) — telling the
  model that `employer_name` is never the letterhead of whoever issued the document.
- **Unit detection on boxes.** The prompt asks for normalised 0–1 coordinates; the model
  answers in raw pixels roughly half the time. The original code clamped to 1.0, which
  silently parked every overlay in the bottom-right corner. It now detects the unit and
  converts.

Neither was visible until the evals ran against a real model. A 3B model on consumer
hardware is also genuinely non-deterministic — repeat runs move several points — which is
exactly why the regression diff exists instead of a single "it worked" screenshot.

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

**The model is never asked where anything is.** The first version requested a bounding
box per field and the model answered confidently, a line off. A 3B VLM reads text well
and grounds it badly, and a box pointing at the wrong text is worse than no box: the
overlay exists to be evidence. Now the model extracts the *value* and OCR
(`app/anchor.py`) finds *where that value appears*. Two systems, each doing the part it
is good at — and when OCR cannot find the value, the field simply shows no box instead of
pointing somewhere plausible and wrong.

**Boxes are normalised 0–1, not pixels.** The overlay is positioned in percentages, so it
lands correctly at any render scale without the UI knowing the image dimensions.

**Cost is tracked even though it is zero.** Local inference has no per-token bill, so the
Ops panel reports what the same volume *would* have cost on a hosted API. That is the
number that makes the on-prem argument concrete instead of ideological.

**Normalisation compares meaning, not formatting.** `R$ 1.234,56`, `1234.56` and
`$1,234.56` are the same value; a date is compared by its digits. Anything looser starts
hiding real errors, anything stricter fails on formatting noise.

---

## The interface

Three panels, the way an operations tool is actually used:

- **Inbox** — the work queue, with straight-through rate and what is waiting. An operator
  does not open one document, they work through a list.
- **Document** — the page as paper, with the extracted value ruled on it when you hover
  the field. Above it: what produced this result (model, time, tokens), an **audit trail**
  (extraction → gate → every operator correction), and export/approve.
- **Fields** — value, confidence, and a `review` stamp on anything the gate held back.
- **Consistency** — the checks that confidence cannot do: does subtotal + tax equal the
  total, is the due date after the issue date, is net pay below gross, are the required
  fields there at all. `invoice_003` in the sample set does not add up on purpose
  (8,940.00 + 733.08 ≠ 9,873.08) and the tool refuses to approve it — *"Blocked — figures
  disagree"* — even though the model read all three numbers perfectly at high confidence.
  Supplier invoices arrive wrong often enough that a verification pipeline has to catch it.

`Approve` stays disabled while anything is pending or failing: the tool will not let you
sign off on something nobody looked at.

The account chip in the corner is chrome. Everything else — counts, statuses, timings,
audit events, the export payload — is read from what was actually processed.

## What this is not

A production system. There is no auth, no multi-page PDF splitting, no queue worker, and
the golden set is four documents. It is a working demo of the parts usually skipped in
demos — the gate, the evals and the human loop.

The documents are synthetic, generated by `tools/make_samples.py`. **Vantis Credit is a
fictional lender** used to give the demo a consistent identity; any resemblance to a real
company is coincidental.
