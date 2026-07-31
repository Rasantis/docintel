"""Generate the golden set.

Synthetic documents on purpose: real payslips and invoices carry salary, tax IDs
and bank details, and none of that belongs in a public repo. Generating them also
means the ground truth is exact — every sample ships with the values that produced
it, so the eval set is never guesswork.

Renders HTML -> PNG with headless Edge/Chrome, then writes <name>.expected.json
next to each image.

    python tools/make_samples.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

OUT = os.getenv("VANTIS_SAMPLES", "samples")

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    shutil.which("chromium") or "",
    shutil.which("google-chrome") or "",
]

CSS = """
* { margin:0; padding:0; box-sizing:border-box; }
body { width:1000px; font-family:'Segoe UI',Arial,sans-serif; color:#1a1d23; background:#fff; }
.doc { padding:52px 60px; }
.brand { display:flex; align-items:center; gap:12px; }
.mark { width:34px; height:34px; }
.brandname { font-size:21px; font-weight:800; letter-spacing:-.02em; color:#0f2b46; }
.brandname span { color:#c8952a; }
.tagline { font-size:10.5px; letter-spacing:.16em; text-transform:uppercase; color:#8a94a3; margin-top:2px; }
.head { display:flex; justify-content:space-between; align-items:flex-start; border-bottom:2px solid #0f2b46; padding-bottom:22px; }
.title { text-align:right; }
.title h1 { font-size:30px; letter-spacing:.04em; color:#0f2b46; font-weight:800; }
.title .num { font-family:Consolas,monospace; font-size:14px; color:#5b6675; margin-top:6px; }
.grid { display:flex; gap:56px; margin-top:26px; }
.block { flex:1; }
.label { font-size:9.5px; letter-spacing:.14em; text-transform:uppercase; color:#8a94a3; margin-bottom:5px; }
.val { font-size:14px; color:#1a1d23; line-height:1.5; }
.val b { font-weight:600; }
table { width:100%; border-collapse:collapse; margin-top:30px; font-size:13.5px; }
th { text-align:left; background:#f2f5f8; color:#4a5665; font-size:10px; letter-spacing:.1em;
     text-transform:uppercase; padding:11px 12px; border-bottom:1px solid #dde3ea; }
td { padding:12px; border-bottom:1px solid #eef1f5; }
td.n, th.n { text-align:right; font-family:Consolas,monospace; }
.totals { margin-top:24px; margin-left:auto; width:330px; font-size:14px; }
.totals .row { display:flex; justify-content:space-between; padding:9px 0; border-bottom:1px solid #eef1f5; }
.totals .row.grand { border-bottom:none; border-top:2px solid #0f2b46; margin-top:6px; padding-top:13px;
                     font-size:18px; font-weight:800; color:#0f2b46; }
.foot { margin-top:38px; padding-top:16px; border-top:1px solid #eef1f5; font-size:10.5px; color:#8a94a3; }
.stub-head { background:#0f2b46; color:#fff; padding:18px 24px; display:flex; justify-content:space-between; align-items:center; }
.stub-head .t { font-size:17px; font-weight:700; letter-spacing:.03em; }
.stub-head .p { font-size:11.5px; opacity:.85; font-family:Consolas,monospace; }
.pay { display:flex; gap:0; margin-top:0; border:1px solid #dde3ea; border-top:none; }
.pay .col { flex:1; padding:20px 24px; }
.pay .col + .col { border-left:1px solid #eef1f5; }
.net { background:#f6f9fc; border:1px solid #dde3ea; border-top:none; padding:20px 24px;
       display:flex; justify-content:space-between; align-items:center; }
.net .k { font-size:11px; letter-spacing:.12em; text-transform:uppercase; color:#5b6675; }
.net .v { font-size:27px; font-weight:800; color:#0f2b46; font-family:Consolas,monospace; }
"""

MARK = """<svg class="mark" viewBox="0 0 40 40" xmlns="http://www.w3.org/2000/svg">
<path d="M20 3 L35 11 V24 C35 31 28 36 20 38 C12 36 5 31 5 24 V11 Z" fill="#0f2b46"/>
<path d="M13 19 l5 5 l9 -10" stroke="#c8952a" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""


def brand() -> str:
    return f"""<div class="brand">{MARK}
      <div><div class="brandname">VANTIS<span>CREDIT</span></div>
      <div class="tagline">Lending Operations</div></div></div>"""


INVOICES = [
    {
        "name": "invoice_001",
        "invoice_number": "INV-2026-0418",
        "issue_date": "2026-03-14",
        "due_date": "2026-04-13",
        "vendor_name": "Redwood Analytics LLC",
        "vendor_tax_id": "84-3921745",
        "bill_to": "Vantis Credit, 400 Harbor St, Boston, MA",
        "currency": "USD",
        "items": [
            ("Credit risk data feed — March", "1", "4,200.00", "4,200.00"),
            ("Bureau API calls (28,400 @ 0.04)", "28,400", "0.04", "1,136.00"),
            ("Dedicated support retainer", "1", "950.00", "950.00"),
        ],
        "subtotal": "6,286.00",
        "tax": "408.59",
        "total": "6,694.59",
    },
    {
        "name": "invoice_002",
        "invoice_number": "2026/0092-B",
        "issue_date": "11 Feb 2026",
        "due_date": "13 Mar 2026",
        "vendor_name": "Meridian Print & Mail Co.",
        "vendor_tax_id": "27-6650183",
        "bill_to": "Vantis Credit — Accounts Payable",
        "currency": "USD",
        "items": [
            ("Statement printing (12,000 units)", "12,000", "0.11", "1,320.00"),
            ("Certified mail postage", "3,180", "0.68", "2,162.40"),
        ],
        "subtotal": "3,482.40",
        "tax": "0.00",
        "total": "3,482.40",
    },
    {
        # This one does not add up on purpose: 8,940.00 + 733.08 is 9,673.08,
        # not 9,873.08. Supplier invoices arrive wrong often enough that a
        # verification pipeline has to catch it — and no confidence score will,
        # because the model reads all three numbers perfectly.
        "name": "invoice_003",
        "invoice_number": "RS-4471",
        "issue_date": "2026-04-02",
        "due_date": "2026-05-02",
        "vendor_name": "Halloway Facilities Services",
        "vendor_tax_id": "45-8817203",
        "bill_to": "Vantis Credit — Facilities",
        "currency": "USD",
        "items": [
            ("Quarterly cleaning contract", "3", "2,180.00", "6,540.00"),
            ("Emergency callout (weekend)", "2", "1,200.00", "2,400.00"),
        ],
        "subtotal": "8,940.00",
        "tax": "733.08",
        "total": "9,873.08",
    },
]

PAYSTUBS = [
    {
        "name": "paystub_001",
        "employee_name": "Marcus T. Whitfield",
        "employer_name": "Cascade Logistics Group",
        "period_start": "2026-02-16",
        "period_end": "2026-02-29",
        "pay_date": "2026-03-05",
        "gross": "5,416.67",
        "net": "3,948.21",
        "federal": "812.50",
        "state": "324.00",
        "fica": "331.96",
        "ytd_gross": "27,083.35",
    },
    {
        "name": "paystub_002",
        "employee_name": "Aisha N. Bennett",
        "employer_name": "Northgate Health Partners",
        "period_start": "03/01/2026",
        "period_end": "03/15/2026",
        "pay_date": "03/20/2026",
        "gross": "3,240.00",
        "net": "2,491.83",
        "federal": "421.20",
        "state": "162.00",
        "fica": "164.97",
        "ytd_gross": "19,440.00",
    },
]


# Injected into every sample: after layout, it measures each element tagged with
# data-field and leaves the normalised rectangles in the DOM, where --dump-dom
# picks them up. Beats hand-guessing coordinates, and stays correct if the CSS
# ever changes.
PROBE = """<pre id="__rects" style="display:none"></pre>
<script>
window.addEventListener('load', function () {
  var out = {};
  document.querySelectorAll('[data-field]').forEach(function (el) {
    var r = el.getBoundingClientRect();
    // absolute page pixels: the screenshot is taken at the same scale, so the
    // Python side can map these onto the cropped PNG without guessing which
    // height the browser used to normalise
    out[el.dataset.field] = {
      x: Math.round(r.left + window.scrollX), y: Math.round(r.top + window.scrollY),
      w: Math.round(r.width), h: Math.round(r.height)
    };
  });
  document.getElementById('__rects').textContent = JSON.stringify(out);
});
</script>"""


def invoice_html(d: dict) -> str:
    rows = "".join(
        f"<tr><td>{desc}</td><td class='n'>{qty}</td><td class='n'>{unit}</td><td class='n'>{tot}</td></tr>"
        for desc, qty, unit, tot in d["items"]
    )
    return f"""<html><head><meta charset="utf-8"><style>{CSS}</style></head><body><div class="doc">
<div class="head">{brand()}
  <div class="title"><h1>INVOICE</h1>
  <div class="num" data-field="invoice_number">{d['invoice_number']}</div></div></div>
<div class="grid">
  <div class="block"><div class="label">From</div>
    <div class="val"><b data-field="vendor_name">{d['vendor_name']}</b><br>
    Tax ID <span data-field="vendor_tax_id">{d['vendor_tax_id']}</span></div></div>
  <div class="block"><div class="label">Bill to</div>
    <div class="val" data-field="bill_to">{d['bill_to']}</div></div>
  <div class="block"><div class="label">Issue date</div>
    <div class="val"><b data-field="issue_date">{d['issue_date']}</b></div>
    <div class="label" style="margin-top:14px">Due date</div>
    <div class="val"><b data-field="due_date">{d['due_date']}</b></div></div>
</div>
<table><thead><tr><th>Description</th><th class="n">Qty</th><th class="n">Unit</th><th class="n">Amount</th></tr></thead>
<tbody>{rows}</tbody></table>
<div class="totals">
  <div class="row"><span>Subtotal</span><span data-field="subtotal">{d['currency']} {d['subtotal']}</span></div>
  <div class="row"><span>Tax</span><span data-field="tax">{d['currency']} {d['tax']}</span></div>
  <div class="row grand"><span>Total due</span>
    <span data-field="total_amount">{d['currency']} {d['total']}</span></div>
</div>
<div class="foot">Remit within terms. Reference {d['invoice_number']} on payment.
  Vantis Credit · Accounts Payable · ap@vantiscredit.example</div>
</div>{PROBE}</body></html>"""


def paystub_html(d: dict) -> str:
    return f"""<html><head><meta charset="utf-8"><style>{CSS}</style></head><body><div class="doc">
<div class="head">{brand()}
  <div class="title"><h1>EARNINGS STATEMENT</h1>
  <div class="num">Pay date <span data-field="pay_date">{d['pay_date']}</span></div></div></div>
<div class="stub-head" style="margin-top:26px">
  <div><div class="t" data-field="employee_name">{d['employee_name']}</div>
    <div class="p" data-field="employer_name">{d['employer_name']}</div></div>
  <div class="p">Period <span data-field="pay_period_start">{d['period_start']}</span> —
    <span data-field="pay_period_end">{d['period_end']}</span></div>
</div>
<div class="pay">
  <div class="col"><div class="label">Gross pay</div>
    <div class="val" data-field="gross_pay"
      style="font-size:20px;font-weight:700;font-family:Consolas,monospace">{d['gross']}</div>
    <div class="label" style="margin-top:16px">YTD gross</div>
    <div class="val" data-field="ytd_gross" style="font-family:Consolas,monospace">{d['ytd_gross']}</div></div>
  <div class="col"><div class="label">Federal income tax</div>
    <div class="val" data-field="federal_tax" style="font-family:Consolas,monospace">-{d['federal']}</div>
    <div class="label" style="margin-top:12px">State tax</div>
    <div class="val" style="font-family:Consolas,monospace">-{d['state']}</div>
    <div class="label" style="margin-top:12px">FICA</div>
    <div class="val" style="font-family:Consolas,monospace">-{d['fica']}</div></div>
</div>
<div class="net"><span class="k">Net pay this period</span>
  <span class="v" data-field="net_pay">{d['net']}</span></div>
<div class="foot">This statement is issued for income verification.
  Questions: payroll@{d['employer_name'].split()[0].lower()}.example</div>
</div>{PROBE}</body></html>"""


def truth_invoice(d: dict) -> dict:
    f = lambda v: {"value": v}  # noqa: E731
    return {
        "document_type": "invoice",
        "fields": {
            "invoice_number": f(d["invoice_number"]),
            "issue_date": f(d["issue_date"]),
            "due_date": f(d["due_date"]),
            "vendor_name": f(d["vendor_name"]),
            "vendor_tax_id": f(d["vendor_tax_id"]),
            "bill_to": f(d["bill_to"]),
            "subtotal": f(d["subtotal"]),
            "tax": f(d["tax"]),
            "total_amount": f(d["total"]),
            "currency": f(d["currency"]),
        },
    }


def truth_paystub(d: dict) -> dict:
    f = lambda v: {"value": v}  # noqa: E731
    return {
        "document_type": "paystub",
        "fields": {
            "employee_name": f(d["employee_name"]),
            "employer_name": f(d["employer_name"]),
            "pay_period_start": f(d["period_start"]),
            "pay_period_end": f(d["period_end"]),
            "pay_date": f(d["pay_date"]),
            "gross_pay": f(d["gross"]),
            "net_pay": f(d["net"]),
            "federal_tax": f(d["federal"]),
            "ytd_gross": f(d["ytd_gross"]),
        },
    }


def render(html: str, out_png: str) -> dict | None:
    browser = next((b for b in BROWSERS if b and os.path.exists(b)), None)
    if not browser:
        print("  ! no Edge/Chrome found — skipping render", file=sys.stderr)
        return None
    # both paths must be absolute: headless resolves --screenshot against its own
    # working directory, not ours, and silently writes nowhere useful otherwise
    out_png = os.path.abspath(out_png)
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as fh:
        fh.write(html)
        tmp = os.path.abspath(fh.name)
    try:
        proc = subprocess.run(
            [browser, "--headless", "--disable-gpu", "--hide-scrollbars",
             f"--screenshot={out_png}", "--window-size=1000,1300",
             "--virtual-time-budget=4000",
             "file:///" + tmp.replace("\\", "/")],
            capture_output=True, timeout=120, check=False,
        )
        if not os.path.exists(out_png):
            print(f"  ! render failed: {proc.stderr.decode(errors='ignore')[:200]}", file=sys.stderr)
            return None
        return _trim_whitespace(out_png)
    finally:
        os.unlink(tmp)


def _trim_whitespace(path: str, pad: int = 28) -> dict | None:
    """Crop the empty page margins and report exactly what was removed.

    The caller needs the crop rectangle: the probe measured against the full
    rendered page, so every box has to be re-based onto the cropped image or it
    lands offset — which is precisely the kind of bug you only see once the
    overlay is drawn on screen.
    """
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return None
    im = Image.open(path).convert("RGB")
    full_w, full_h = im.size
    bg = Image.new("RGB", im.size, (255, 255, 255))
    bbox = ImageChops.difference(im, bg).getbbox()
    if not bbox:
        return None
    left, top, right, bottom = bbox
    crop = (
        max(0, left - pad), max(0, top - pad),
        min(full_w, right + pad), min(full_h, bottom + pad),
    )
    im.crop(crop).save(path)
    return {"crop": crop, "full": (full_w, full_h)}


def measure(html: str) -> dict[str, dict[str, float]]:
    """Render once with --dump-dom and read the rectangles the probe left behind."""
    browser = next((b for b in BROWSERS if b and os.path.exists(b)), None)
    if not browser:
        return {}
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as fh:
        fh.write(html)
        tmp = os.path.abspath(fh.name)
    try:
        proc = subprocess.run(
            [browser, "--headless", "--disable-gpu", "--dump-dom",
             "--virtual-time-budget=4000", "--window-size=1000,1300",
             "file:///" + tmp.replace("\\", "/")],
            capture_output=True, timeout=120, check=False,
        )
        dom = proc.stdout.decode("utf-8", errors="ignore")
        m = re.search(r'id="__rects"[^>]*>(\{.*?\})</pre>', dom, re.S)
        if not m:
            return {}
        return json.loads(m.group(1).replace("&quot;", '"'))
    except Exception:
        return {}
    finally:
        os.unlink(tmp)


def rescale(boxes: dict, crop_info: dict | None) -> dict:
    """Re-base normalised boxes from the full rendered page onto the cropped PNG."""
    if not crop_info:
        return {}
    left, top, right, bottom = crop_info["crop"]
    crop_w, crop_h = right - left, bottom - top
    out = {}
    for k, b in boxes.items():
        # absolute page pixels -> minus the crop origin -> normalised against
        # the cropped image the UI actually renders
        out[k] = {
            "page": 0,
            "x": round(max(0.0, min(1.0, (b["x"] - left) / crop_w)), 4),
            "y": round(max(0.0, min(1.0, (b["y"] - top) / crop_h)), 4),
            "w": round(max(0.0, min(1.0, b["w"] / crop_w)), 4),
            "h": round(max(0.0, min(1.0, b["h"] / crop_h)), 4),
        }
    return out


def write_sample(name: str, html: str, truth: dict) -> bool:
    png = os.path.join(OUT, f"{name}.png")
    crop_info = render(html, png)
    ok = os.path.exists(png)
    boxes = rescale(measure(html), crop_info)
    for field, box in boxes.items():
        if field in truth["fields"]:
            truth["fields"][field]["box"] = box
    with open(os.path.join(OUT, f"{name}.expected.json"), "w", encoding="utf-8") as fh:
        json.dump(truth, fh, indent=2, ensure_ascii=False)
    print(f"  {name}  ({len(boxes)} boxes measured)")
    return ok


def main() -> None:
    os.makedirs(OUT, exist_ok=True)
    made = 0
    for d in INVOICES:
        made += write_sample(d["name"], invoice_html(d), truth_invoice(d))
    for d in PAYSTUBS:
        made += write_sample(d["name"], paystub_html(d), truth_paystub(d))
    print(f"\n{made} images + {len(INVOICES) + len(PAYSTUBS)} ground-truth files -> {OUT}/")


if __name__ == "__main__":
    main()
