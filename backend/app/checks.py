"""Consistency checks.

Extraction accuracy is only half the problem. The other half is whether the
numbers make sense together: an invoice whose lines do not add up to its total
has either been misread or been tampered with, and in a lending file both are
worth stopping for.

These run after extraction and before anything is approved. They catch what a
confidence score cannot — the model can be perfectly certain about a total that
contradicts the subtotal it also read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class Check:
    label: str
    status: str  # pass | fail | missing
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"label": self.label, "status": self.status, "detail": self.detail}


def as_number(value: Any) -> float | None:
    """Parse money as printed anywhere: 1,234.56 · 1.234,56 · USD 1234.56."""
    if value is None:
        return None
    t = re.sub(r"[^\d.,-]", "", str(value))
    if not t:
        return None
    # last separator decides the decimal mark
    if "," in t and "." in t:
        t = t.replace(",", "") if t.rfind(".") > t.rfind(",") else t.replace(".", "").replace(",", ".")
    elif "," in t:
        t = t.replace(",", ".") if len(t.split(",")[-1]) == 2 else t.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def _v(fields: dict, name: str) -> Any:
    f = fields.get(name)
    if f is None:
        return None
    return f.get("value") if isinstance(f, dict) else getattr(f, "value", None)


def run_checks(doc_type: str, fields: dict, required: list[str] | None = None) -> list[dict[str, str]]:
    checks: list[Check] = []

    # 1. everything the downstream system needs in order to do anything
    required = required or REQUIRED.get(doc_type, [])
    missing = [n for n in required if not _v(fields, n)]
    checks.append(
        Check(
            "Required fields present",
            "pass" if not missing else "missing",
            "all present" if not missing else f"missing: {', '.join(n.replace('_', ' ') for n in missing)}",
        )
    )

    if doc_type == "invoice":
        sub, tax, total = (as_number(_v(fields, n)) for n in ("subtotal", "tax", "total_amount"))
        if None in (sub, tax, total):
            checks.append(Check("Subtotal + tax = total", "missing", "needs subtotal, tax and total"))
        else:
            diff = abs((sub + tax) - total)
            checks.append(
                Check(
                    "Subtotal + tax = total",
                    "pass" if diff < 0.02 else "fail",
                    f"{sub:,.2f} + {tax:,.2f} = {sub + tax:,.2f} vs {total:,.2f}"
                    + ("" if diff < 0.02 else f" — off by {diff:,.2f}"),
                )
            )

        issue, due = _v(fields, "issue_date"), _v(fields, "due_date")
        if issue and due:
            di, dd = _digits(issue), _digits(due)
            if len(di) == 8 and len(dd) == 8:
                checks.append(
                    Check(
                        "Due date after issue date",
                        "pass" if dd >= di else "fail",
                        f"{issue} → {due}" + ("" if dd >= di else " — due before issued"),
                    )
                )

    if doc_type == "paystub":
        gross, net, fed = (as_number(_v(fields, n)) for n in ("gross_pay", "net_pay", "federal_tax"))
        if gross is None or net is None:
            checks.append(Check("Net pay below gross", "missing", "needs gross and net pay"))
        else:
            checks.append(
                Check(
                    "Net pay below gross",
                    "pass" if net <= gross else "fail",
                    f"net {net:,.2f} of gross {gross:,.2f}"
                    + ("" if net <= gross else " — net exceeds gross"),
                )
            )
            if fed is not None:
                implied = gross - net
                checks.append(
                    Check(
                        "Deductions account for the gap",
                        "pass" if fed <= implied + 0.02 else "fail",
                        f"gap {implied:,.2f}, federal tax alone {fed:,.2f}"
                        + ("" if fed <= implied + 0.02 else " — deduction larger than the gap"),
                    )
                )

        ytd, gross2 = as_number(_v(fields, "ytd_gross")), as_number(_v(fields, "gross_pay"))
        if ytd is not None and gross2 is not None:
            checks.append(
                Check(
                    "YTD at least one period",
                    "pass" if ytd >= gross2 - 0.02 else "fail",
                    f"YTD {ytd:,.2f} vs this period {gross2:,.2f}"
                    + ("" if ytd >= gross2 - 0.02 else " — YTD below a single period"),
                )
            )

    return [c.as_dict() for c in checks]


def _digits(value: str) -> str:
    """Dates come in every format; compare them as YYYYMMDD when we can."""
    d = re.sub(r"\D", "", str(value))
    if len(d) == 8 and d[:2] in ("19", "20"):
        return d
    if len(d) == 8:  # dd/mm/yyyy or mm/dd/yyyy — assume the year is at the end
        return d[4:] + d[2:4] + d[:2]
    return d


REQUIRED: dict[str, list[str]] = {
    "invoice": ["invoice_number", "vendor_name", "total_amount", "due_date"],
    "paystub": ["employee_name", "employer_name", "gross_pay", "net_pay", "pay_date"],
}
