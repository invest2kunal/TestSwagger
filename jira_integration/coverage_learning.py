"""Self-learning: track payload runs and suggest new combinations for coverage expansion."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LEARNINGS_FILE = Path(__file__).resolve().parents[1].parent / "payment" / "coverage_learnings.json"


def _comb_key(payload: dict) -> str:
    """Extract a coverage key from payload: (amount_range, currency, paymentMethod)."""
    amt = payload.get("amount")
    if amt is None:
        amt_range = "null"
    elif isinstance(amt, (int, float)):
        if amt <= 0:
            amt_range = "<=0"
        elif amt < 1:
            amt_range = "0-1"
        elif amt < 100:
            amt_range = "1-100"
        else:
            amt_range = "100+"
    else:
        amt_range = "other"
    curr = str(payload.get("currency", ""))[:10]
    pm = str(payload.get("paymentMethod", ""))[:20]
    return f"{amt_range}|{curr}|{pm}"


def record_run(results: list[dict[str, Any]]) -> None:
    """Record a payload run for learning. Persists to coverage_learnings.json."""
    LEARNINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {}
    if LEARNINGS_FILE.exists():
        try:
            data = json.loads(LEARNINGS_FILE.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    tested = set(data.get("tested_combinations", []))
    for r in results:
        payload = r.get("request", {})
        if payload:
            tested.add(_comb_key(payload))
    data["tested_combinations"] = list(tested)
    data["run_count"] = data.get("run_count", 0) + 1
    LEARNINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def suggest_new_combinations(
    existing_payloads: dict[str, list],
    base_payload: dict,
) -> list[dict[str, Any]]:
    """
    Suggest payloads for untested combinations to expand coverage.
    Returns list of {"id": ..., "description": ..., "payload": ...}.
    """
    if not LEARNINGS_FILE.exists():
        return []
    try:
        data = json.loads(LEARNINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    tested = set(data.get("tested_combinations", []))

    # All combinations we could try
    currencies = ["USD", "EUR", "GBP", "INR", "EUROS", "X"]  # EUROS=5 bytes
    methods = ["paypal", "card", "rupee", "bank"]
    amounts = [0, -1, 0.01, 10, 100, 999999]

    suggested: list[dict[str, Any]] = []
    sid = 1
    for amt in amounts:
        for curr in currencies:
            for pm in methods:
                p = {**base_payload, "amount": amt, "currency": curr, "paymentMethod": pm}
                key = _comb_key(p)
                if key not in tested:
                    tested.add(key)
                    desc = f"Coverage: amount={amt}, currency={curr}, paymentMethod={pm}"
                    suggested.append({
                        "id": f"learn_{sid:03d}",
                        "description": desc,
                        "payload": p,
                    })
                    sid += 1
                    if len(suggested) >= 20:
                        return suggested
    return suggested
