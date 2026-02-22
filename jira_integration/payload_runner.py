"""Run generated payloads against an API."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

import requests


def check_api_health(api_base_url: str, timeout: int = 5) -> bool:
    """Check if the API is up by hitting GET /api/status. Returns True if up."""
    url = f"{api_base_url.rstrip('/')}/api/status"
    try:
        resp = requests.get(url, timeout=timeout)
        return resp.status_code == 200
    except Exception:
        return False


def run_payloads(
    payloads_path: Path,
    api_base_url: str = "http://localhost:8081",
    timeout: int = 10,
    on_each: Callable[[dict, dict], None] | None = None,
) -> list[dict[str, Any]]:
    """
    Load payloads.json and POST each payload to POST {api_base_url}/api/payment.
    If on_each(request, result) is provided, it is called after each request for real-time updates.
    Returns list of results.
    """
    if not payloads_path.exists():
        return []

    data = json.loads(payloads_path.read_text(encoding="utf-8"))
    url = f"{api_base_url.rstrip('/')}/api/payment"
    results: list[dict[str, Any]] = []
    categories = ("positive", "negative", "boundary", "acceptance_criteria", "learned")

    for category in categories:
        for case in data.get(category, []):
            case_id = case.get("id", "unknown")
            payload = case.get("payload", {})

            req_info = {"id": case_id, "category": category, "request": payload}
            if on_each:
                on_each(req_info, None)  # Signal request about to be sent

            try:
                resp = requests.post(
                    url,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=timeout,
                )
                result = {
                    "id": case_id,
                    "description": case.get("description", ""),
                    "category": category,
                    "request": payload,
                    "request_url": url,
                    "status": resp.status_code,
                    "response": resp.text,
                    "error": None,
                    "expected_status": case.get("expected_status"),
                    "expected_reason": case.get("expected_reason"),
                    "expected_status_str": case.get("expected_status_str"),
                }
            except Exception as e:
                result = {
                    "id": case_id,
                    "description": case.get("description", ""),
                    "category": category,
                    "request": payload,
                    "request_url": url,
                    "status": None,
                    "response": None,
                    "error": str(e),
                    "expected_status": case.get("expected_status"),
                    "expected_reason": case.get("expected_reason"),
                    "expected_status_str": case.get("expected_status_str"),
                }

            results.append(result)
            if on_each:
                on_each(req_info, result)

    # Record for self-learning coverage expansion
    try:
        from .coverage_learning import record_run
        record_run(results)
    except Exception:
        pass

    return results
