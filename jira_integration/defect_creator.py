"""Create Jira defects when actual response doesn't match expected."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .jira_client import JiraClient

_DEFAULT_MAPPING_PATH = Path(__file__).resolve().parent / "sampleyaml" / "defect_mapping.json"


def _get_actual_reason(result: dict[str, Any]) -> str | None:
    """Extract 'reason' from response body."""
    resp = result.get("response")
    if not resp:
        return None
    try:
        data = json.loads(resp) if isinstance(resp, str) else resp
        return data.get("reason") or data.get("message")
    except Exception:
        return None


def _get_actual_status_str(result: dict[str, Any]) -> str:
    raw = _get_actual_status_from_body(result)
    return "Approved" if raw == "approved" else ("Rejected" if raw == "rejected" else (raw or "unknown"))


def _is_mismatch(result: dict[str, Any]) -> tuple[bool, str | None, str | None]:
    """
    Check if actual response doesn't match expected.
    Returns (is_mismatch, expected_desc, actual_desc).
    Handles: expect Approved, expect Rejected, expect Rejected with specific message.
    """
    expected_status_str = (result.get("expected_status_str") or "").strip()
    expected_reason = result.get("expected_reason")
    expected_status = result.get("expected_status")

    if not expected_status_str:
        return False, None, None

    actual_status_str = _get_actual_status_str(result)
    actual_reason = _get_actual_reason(result)
    actual_http = result.get("status")

    # Expected Approved: actual must be Approved
    if expected_status_str.lower() == "approved":
        if actual_status_str.lower() != "approved":
            return True, "Approved", f"Rejected" + (f" (reason: {actual_reason})" if actual_reason else "")

    # Expected Rejected: actual must be Rejected, and if expected_reason set, reason must match
    elif expected_status_str.lower() == "rejected":
        if actual_status_str.lower() != "rejected":
            return True, f"Rejected" + (f" (reason: {expected_reason})" if expected_reason else ""), actual_status_str
        if expected_reason and actual_reason and actual_reason.strip() != expected_reason.strip():
            return True, f"Rejected (reason: {expected_reason})", f"Rejected (reason: {actual_reason})"

    return False, None, None


def create_defects_for_mismatches(
    results: list[dict[str, Any]],
    jira_client: JiraClient | None,
    project_key: str,
    assignee_id: str | None,
    story_key: str = "",
    mapping_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """
    For each result where expected != actual: create defect or update existing.
    If test previously failed (defect exists) but now passes → mark defect Done.
    If test still fails and defect exists → add comment; else create new defect.
    Returns list of {"result_id": str, "defect_key": str, "expected_reason": str, "actual": str, "action": "created"|"updated"|"closed"}.
    """
    defects: list[dict[str, Any]] = []
    if not jira_client or not project_key:
        return defects

    map_path = Path(mapping_path) if mapping_path else _DEFAULT_MAPPING_PATH
    mapping: dict[str, str] = {}
    if map_path.exists():
        try:
            mapping = json.loads(map_path.read_text(encoding="utf-8"))
            if not isinstance(mapping, dict):
                mapping = {}
        except Exception:
            mapping = {}

    mismatch_result_ids = set()
    for r in results:
        is_mismatch, _, _ = _is_mismatch(r)
        if is_mismatch:
            mismatch_result_ids.add(r.get("id", "unknown"))

    def map_key(rid: str) -> str:
        return f"{story_key}:{rid}" if story_key else rid

    # 1. For tracked results that now pass: close defect, remove from mapping
    for map_key_str, defect_key in list(mapping.items()):
        if ":" in map_key_str:
            map_story, result_id = map_key_str.split(":", 1)
            if map_story != story_key:
                continue
        else:
            result_id = map_key_str
            if not story_key:
                continue
        if result_id not in mismatch_result_ids:
            ok, _ = jira_client.close_defect(defect_key)
            if ok:
                defects.append({
                    "result_id": result_id,
                    "defect_key": defect_key,
                    "expected_reason": "",
                    "actual": "",
                    "action": "closed",
                })
            del mapping[map_key_str]

    # 2. For mismatches: create new or add comment to existing
    for r in results:
        is_mismatch, expected, actual = _is_mismatch(r)
        if not is_mismatch:
            continue

        rid = r.get("id", "unknown")
        full_key = map_key(rid)
        existing_defect = mapping.get(full_key)

        desc = r.get("description", "")
        payload_str = json.dumps(r.get("request", {}), indent=2)
        body = (
            f"Test case {rid} failed: expected response did not match actual.\n\n"
            f"Description: {desc}\n\n"
            f"Expected: {expected}\n"
            f"Actual: {actual}\n\n"
            f"Request payload:\n{payload_str}\n\n"
            f"Linked story: {story_key}" if story_key else ""
        )
        exp_short = (expected[:40] + "...") if expected and len(expected) > 40 else (expected or "")
        act_short = (str(actual)[:30] + "...") if actual and len(str(actual)) > 30 else (str(actual) or "")
        summary = f"Payment API {rid}: expected '{exp_short}' got '{act_short}'"[:255]

        if existing_defect:
            comment = f"Still failing. Expected: {expected}. Actual: {actual}."
            ok, _ = jira_client.add_comment(existing_defect, comment)
            if ok:
                defects.append({
                    "result_id": rid,
                    "defect_key": existing_defect,
                    "expected_reason": expected or "",
                    "actual": str(actual) if actual else "",
                    "action": "updated",
                })
        else:
            defect_key, err = jira_client.create_defect(
                project_key=project_key,
                summary=summary[:255],
                description=body,
                assignee_account_id=assignee_id,
            )
            if defect_key:
                mapping[full_key] = defect_key
                defects.append({
                    "result_id": rid,
                    "defect_key": defect_key,
                    "expected_reason": expected or "",
                    "actual": str(actual) if actual else "",
                    "action": "created",
                })

    # Save mapping
    map_path.parent.mkdir(parents=True, exist_ok=True)
    map_path.write_text(json.dumps(mapping, indent=2), encoding="utf-8")

    return defects


def _get_actual_status_from_body(result: dict[str, Any]) -> str | None:
    """Extract 'status' (approved/rejected) from response body."""
    resp = result.get("response")
    if not resp:
        return None
    try:
        data = json.loads(resp) if isinstance(resp, str) else resp
        s = data.get("status")
        return str(s).lower() if s else None
    except Exception:
        return None


def create_defects_for_status_mismatch(
    results: list[dict[str, Any]],
    jira_client: JiraClient | None,
    project_key: str,
    assignee_id: str | None,
) -> list[dict[str, Any]]:
    """
    For simulator: when expected status (Approved/Rejected) != actual, create defect.
    Results must have expected_status_str: "Approved" or "Rejected".
    Returns list of {"result_id": str, "defect_key": str, "expected": str, "actual": str}.
    """
    defects: list[dict[str, Any]] = []
    if not jira_client or not project_key:
        return defects

    for r in results:
        expected = (r.get("expected_status_str") or "").strip()
        if not expected:
            continue

        actual_raw = _get_actual_status_from_body(r)
        actual = "Approved" if actual_raw == "approved" else ("Rejected" if actual_raw == "rejected" else (actual_raw or "unknown"))
        expected_norm = "Approved" if expected.lower() == "approved" else "Rejected"

        if actual.lower() != expected_norm.lower():
            rid = r.get("id", "unknown")
            desc = r.get("description", "")
            payload_str = json.dumps(r.get("request", {}), indent=2)
            reason = _get_actual_reason(r)
            body = (
                f"Simulator use case {rid} failed: expected {expected_norm} but got {actual}.\n\n"
                f"Description: {desc}\n\n"
                f"Expected status: {expected_norm}\n"
                f"Actual status: {actual}\n"
                + (f"Actual reason: {reason}\n" if reason else "")
                + f"\nRequest payload:\n{payload_str}"
            )
            summary = f"Simulator: expected {expected_norm}, got {actual} — {rid}"[:255]

            defect_key, _ = jira_client.create_defect(
                project_key=project_key,
                summary=summary,
                description=body,
                assignee_account_id=assignee_id,
            )
            if defect_key:
                defects.append({
                    "result_id": rid,
                    "defect_key": defect_key,
                    "expected": expected_norm,
                    "actual": actual,
                })

    return defects
