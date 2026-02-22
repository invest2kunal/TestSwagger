"""
API tests for Payment API using generated payloads.
Run: pytest jira_integration/tests/test_payment_api.py -v
Set BASE_URL env or use default mock.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import requests

# Path to payloads
PAYLOADS_PATH = Path(__file__).resolve().parents[1] / "sampleyaml" / "payment_test_payloads.json"
BASE_URL = os.getenv("PAYMENT_API_BASE_URL", "https://api.example.com/v1/payments")


def _load_payloads() -> dict:
    if not PAYLOADS_PATH.exists():
        return {"positive": [], "negative": [], "boundary": []}
    return json.loads(PAYLOADS_PATH.read_text(encoding="utf-8"))


_PAYLOADS = _load_payloads()


@pytest.mark.parametrize("case", _PAYLOADS.get("positive", []), ids=lambda c: c["id"])
def test_positive_cases(case):
    """Positive tests: expect 2xx success."""
    payload = case["payload"]
    resp = requests.post(
        f"{BASE_URL}/payment",
        json=payload,
        headers={"Content-Type": "application/json"},
        timeout=10,
    )
    assert resp.status_code in (200, 201), (
        f"{case['id']}: {case['description']} -> {resp.status_code} {resp.text}"
    )


@pytest.mark.parametrize("case", _PAYLOADS.get("negative", []), ids=lambda c: c["id"])
def test_negative_cases(case):
    """Negative tests: expect 4xx (validation error)."""
    payload = case["payload"]
    resp = requests.post(
        f"{BASE_URL}/payment",
        json=payload,
        headers={"Content-Type": "application/json"},
        timeout=10,
    )
    assert resp.status_code in (400, 422), (
        f"{case['id']}: {case['description']} expected 4xx, got {resp.status_code}"
    )


@pytest.mark.parametrize("case", _PAYLOADS.get("boundary", []), ids=lambda c: c["id"])
def test_boundary_cases(case):
    """Boundary tests: validate edge behavior (may be positive or negative)."""
    payload = case["payload"]
    resp = requests.post(
        f"{BASE_URL}/payment",
        json=payload,
        headers={"Content-Type": "application/json"},
        timeout=10,
    )
    # Boundary tests: document actual behavior (2xx or 4xx)
    assert resp.status_code in (200, 201, 400, 422), (
        f"{case['id']}: unexpected status {resp.status_code}"
    )
