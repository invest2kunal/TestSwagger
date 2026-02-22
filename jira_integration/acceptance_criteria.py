"""Parse Jira story description for acceptance criteria and generate payloads from them."""

from __future__ import annotations

import json
import re
from typing import Any


def _extract_expected_reason(text: str) -> str | None:
    """Extract 'reject with message "X"' or 'Then reject with message "X"' from text."""
    m = re.search(r'reject\s+with\s+message\s+"([^"]+)"', text, re.IGNORECASE)
    return m.group(1) if m else None


def extract_acceptance_criteria(description: str) -> list[tuple[str, str | None]]:
    """
    Extract (criterion_clause, expected_reason) from description.
    criterion_clause: conditions (Given part or full if-reject line).
    expected_reason: from "reject with message X" if present.
    """
    if not description or not description.strip():
        return []

    text = description.replace("\r\n", "\n").replace("\r", "\n")
    criteria: list[tuple[str, str | None]] = []

    # 1. Given-When-Then: full block includes Then for expected_reason
    parts = re.split(r"\bGiven\s+", text, flags=re.IGNORECASE)
    for part in parts[1:]:
        block = part.split("\n\n")[0].strip()  # one AC block
        expected = _extract_expected_reason(block)
        m = re.search(r"^(.+?)(?:\s+When\s|$|\n)", block, re.IGNORECASE | re.DOTALL)
        clause = m.group(1).strip() if m else block.split("\n")[0].strip()
        if clause and len(clause) > 5 and ("paymentmethod" in clause.lower() or "currency" in clause.lower() or "amount" in clause.lower()):
            criteria.append((clause, expected))

    # 2. If-reject style
    if not criteria:
        parts = re.split(r"\bif\s+", text, flags=re.IGNORECASE)
        for part in parts[1:]:
            m = re.search(r"^(.+?reject[^.]*\.?)\s*$", part, re.IGNORECASE | re.DOTALL)
            clause = m.group(1).strip() if m else part.split("\n")[0].strip()
            if clause and len(clause) > 5:
                criteria.append((clause, _extract_expected_reason(clause)))

    # 3. Line-by-line fallback
    if not criteria:
        for line in text.split("\n"):
            stripped = line.strip()
            if "given " in stripped.lower() and len(stripped) > 20:
                g = re.search(r"given\s+(.+?)(?:\s+when\s|$)", stripped, re.IGNORECASE)
                if g:
                    criteria.append((g.group(1).strip(), None))
            if len(stripped) > 10 and ("if " in stripped.lower() and "reject" in stripped.lower()):
                criteria.append((stripped, _extract_expected_reason(stripped)))

    return list(dict.fromkeys((c, e) for c, e in criteria))


def _parse_conditions_from_criterion(text: str) -> dict[str, Any]:
    """
    Parse conditions from criterion text to build payload.
    Extracts: amount, currency, paymentMethod from natural language.
    """
    lower = text.lower()
    out: dict[str, Any] = {}

    # Amount: "amount is -1", "amount is 123", "more than 1212121212", "between 999 to 1100"
    amt_m1 = re.search(r"amount\s+is\s+(-?\d+(?:\.\d+)?)", lower)
    if amt_m1:
        out["amount"] = float(amt_m1.group(1)) if "." in amt_m1.group(1) else int(amt_m1.group(1))
    amt_range = re.search(r"amount\s+is\s+between\s+(\d+)\s+to\s+(\d+)", lower)
    if amt_range:
        lo, hi = int(amt_range.group(1)), int(amt_range.group(2))
        out["amount"] = (lo + hi) // 2  # middle of range
    amt_more = re.search(r"(?:more than|>\s*|greater than)\s*(\d[\d,\.]*)", lower)
    if amt_more and "amount" not in out:
        raw = amt_more.group(1).replace(",", "")
        val = float(raw) if "." in raw else int(float(raw))
        out["amount"] = val + 1 if val == int(val) else val + 0.01
    if "amount" in lower and "-1" in lower and "amount" not in out:
        out["amount"] = -1

    # Currency: "currency is USD", "currency is INR", "currency is EUR"
    curr = re.search(r"currency\s+is\s+([A-Za-z]{3})", text, re.IGNORECASE)
    if curr:
        out["currency"] = curr.group(1).upper()
    if "usd" in lower and "currency" not in out:
        out["currency"] = "USD"
    if "inr" in lower and "currency" not in out:
        out["currency"] = "INR"
    if "eur" in lower and "currency" not in out:
        out["currency"] = "EUR"

    # PaymentMethod: "paymentmethod is JCB", "payment method is X" (including EUR/card-like)
    pm = re.search(r"payment\s*method\s+is\s+([A-Za-z]+)", text, re.IGNORECASE)
    if pm:
        out["paymentMethod"] = pm.group(1)
    if "jcb" in lower:
        out["paymentMethod"] = "JCB"
    if "visa" in lower:
        out["paymentMethod"] = "Visa"
    if "rupee" in lower:
        out["paymentMethod"] = "rupee"

    return out


def payloads_from_acceptance_criteria(
    criteria: list[str] | list[tuple[str, str | None]],
    base_payload: dict,
) -> list[dict[str, Any]]:
    """
    Generate one payload per criterion. Adds expected_status/expected_reason when available.
    criteria: list of str (legacy) or list of (clause, expected_reason).
    """
    payloads: list[dict[str, Any]] = []
    seen: set[str] = set()
    idx = [0]

    def add(desc: str, payload: dict, expected_reason: str | None = None):
        key = json.dumps(payload, sort_keys=True)
        if key not in seen:
            seen.add(key)
            idx[0] += 1
            case: dict[str, Any] = {
                "id": f"ac_{idx[0]:03d}",
                "description": desc,
                "payload": dict(payload),
                "expected_status_str": "Rejected" if expected_reason else "Approved",
            }
            if expected_reason:
                case["expected_status"] = 400
                case["expected_reason"] = expected_reason
            payloads.append(case)

    items: list[tuple[str, str | None]] = [
        (c, None) if isinstance(c, str) else (c[0], c[1]) for c in criteria
    ]
    for clause, expected_reason in items:
        parsed = _parse_conditions_from_criterion(clause)
        if not parsed:
            continue
        payload = {**dict(base_payload), **parsed}
        desc = clause[:80].strip() + ("..." if len(clause) > 80 else "")
        add(f"AC from story: {desc}", payload, expected_reason)

    return payloads


def extract_validation_rules(criteria: list[str]) -> dict[str, Any]:
    """
    Extract validation rules from acceptance criteria for the payment API.
    Returns dict with: currency_max_bytes, reject_payment_methods, amount_must_be_positive.
    """
    rules: dict[str, Any] = {
        "currency_max_bytes": 4,
        "reject_payment_methods": ["rupee"],
        "amount_must_be_positive": True,
    }
    reject_methods: set[str] = {"rupee"}
    for c in criteria:
        lower = c.lower()
        if "currency" in lower:
            if re.search(r"4\s*(byte|char)", lower) or "max 4" in lower or "maximum 4" in lower:
                rules["currency_max_bytes"] = 4
            elif re.search(r"3\s*(byte|char)", lower) or "max 3" in lower:
                rules["currency_max_bytes"] = 3
            if "> 4" in lower or "more than 4" in lower or "long" in lower:
                rules["currency_max_bytes"] = 4
        if "rupee" in lower or "mop" in lower or "method of payment" in lower:
            if "reject" in lower or "not allowed" in lower or "not accept" in lower:
                reject_methods.add("rupee")
        if "jcb" in lower and ("reject" in lower or "not allowed" in lower):
            reject_methods.add("JCB")
        if "payment" in lower and ("method" in lower or "mop" in lower):
            for word in ("bitcoin", "crypto", "cash"):
                if word in lower and ("reject" in lower or "not" in lower):
                    reject_methods.add(word)
        if "amount" in lower and ("positive" in lower or "> 0" in lower or "greater than 0" in lower):
            rules["amount_must_be_positive"] = True
        if "amount" in lower and ("zero" in lower or "0" in lower) and "not" in lower:
            rules["amount_must_be_positive"] = True
        if "amount" in lower and ("negative" in lower or "< 0" in lower) and "reject" in lower:
            rules["amount_must_be_positive"] = True
    rules["reject_payment_methods"] = list(reject_methods)
    return rules
