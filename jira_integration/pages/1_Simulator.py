"""Simulator: Define request → response rules. When Run payloads runs from the app, matching requests get the configured response."""

import json
import sys
from pathlib import Path

_WORKSPACE = Path(__file__).resolve().parents[2]
if str(_WORKSPACE) not in sys.path:
    sys.path.insert(0, str(_WORKSPACE))

import requests
import streamlit as st

st.set_page_config(page_title="Payment Simulator", layout="wide")

from jira_integration.defect_creator import create_defects_for_status_mismatch
from jira_integration.jira_client import JiraClient

SIMULATOR_RULES_PATH = _WORKSPACE / "jira_integration" / "sampleyaml" / "simulator_rules.json"


def get_api_base_url() -> str:
    import os
    from dotenv import load_dotenv
    load_dotenv(_WORKSPACE / ".env")
    return os.getenv("PAYMENT_API_BASE_URL", "http://localhost:8081").strip()


def get_defect_config() -> tuple[str, str | None]:
    import os
    from dotenv import load_dotenv
    load_dotenv(_WORKSPACE / ".env")
    proj = os.getenv("JIRA_DEFECT_PROJECT", "SCRUM").strip()
    asn = os.getenv("JIRA_DEFECT_ASSIGNEE", "").strip() or None
    return proj or "SCRUM", asn


def get_jira_client() -> JiraClient | None:
    import os
    from dotenv import load_dotenv
    load_dotenv(_WORKSPACE / ".env")
    base_url = os.getenv("JIRA_BASE_URL", "").strip()
    email = os.getenv("JIRA_EMAIL", "").strip()
    api_token = os.getenv("JIRA_API_TOKEN", "").strip()
    if not all([base_url, email, api_token]):
        return None
    return JiraClient(base_url, email, api_token)


def load_simulator_rules() -> list[dict]:
    if not SIMULATOR_RULES_PATH.exists():
        return []
    try:
        data = json.loads(SIMULATOR_RULES_PATH.read_text(encoding="utf-8"))
        return data.get("rules", [])
    except Exception:
        return []


def save_simulator_rules(rules: list[dict]) -> None:
    SIMULATOR_RULES_PATH.parent.mkdir(parents=True, exist_ok=True)
    SIMULATOR_RULES_PATH.write_text(json.dumps({"rules": rules}, indent=2), encoding="utf-8")


def _print_simulator_state(rules: list) -> None:
    print("\n" + "=" * 50 + " Simulator rules (request → response) " + "=" * 50, flush=True)
    for i, r in enumerate(rules):
        req = r.get("request", {})
        resp = r.get("response", {})
        print(f"  [{i+1}] request={req} → response={resp}", flush=True)
    print("=" * 75 + "\n", flush=True)


st.title("Payment Simulator")

st.markdown(
    "Define **request → response** rules. When payloads are run (from here or from the main app), "
    "if an incoming request matches a rule, the service returns the configured response. "
    "Rules are saved to `sampleyaml/simulator_rules.json`."
)

if "simulator_rules" not in st.session_state:
    st.session_state["simulator_rules"] = load_simulator_rules()
rules = st.session_state["simulator_rules"]

# Add rule form
with st.expander("➕ Add rule (request → response)", expanded=True):
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        request_str = st.text_area(
            "Request (JSON)",
            value='{"amount": 10, "currency": "EUR", "paymentMethod": "paypal"}',
            height=80,
            key="sim_request_input",
        )
    with col2:
        response_status = st.selectbox("Response status", options=["Approved", "Rejected"], key="sim_resp_status")
    with col3:
        response_reason = st.text_input("Response reason (if Rejected)", value="", placeholder="e.g. MOP not allowed", key="sim_resp_reason")
    if st.button("Add rule", key="sim_add_btn"):
        try:
            request_payload = json.loads(request_str)
            response = {"status": response_status.lower()}
            if response_status == "Rejected":
                response["reason"] = response_reason.strip() if response_reason else "as per simulator"
            rules.append({"request": request_payload, "response": response})
            save_simulator_rules(rules)
            st.session_state["simulator_rules"] = rules
            _print_simulator_state(rules)
            st.rerun()
        except json.JSONDecodeError as e:
            st.error(f"Invalid JSON: {e}")

# List rules
st.subheader("Rules")
if not rules:
    st.info("No rules yet. Add one above. Rules apply when Run payloads runs from the main app or from here.")
else:
    for i, r in enumerate(rules):
        with st.container():
            req = r.get("request", {})
            resp = r.get("response", {})
            status = resp.get("status", "approved")
            reason = resp.get("reason", "")
            col_a, col_b = st.columns([4, 1])
            with col_a:
                st.markdown(f"**{i+1}.** `{json.dumps(req)}` → **{status}**" + (f" (reason: {reason})" if reason else ""))
            with col_b:
                if st.button("Remove", key=f"sim_rm_{i}"):
                    rules.pop(i)
                    save_simulator_rules(rules)
                    st.session_state["simulator_rules"] = rules
                    _print_simulator_state(rules)
                    st.rerun()
    st.divider()

# Run (test the rules)
st.subheader("Test rules")
api_url = st.text_input("API base URL", value=get_api_base_url(), key="sim_api_url")
if st.button("Run all rules", type="primary", key="sim_run_btn") and rules:
    _print_simulator_state(rules)
    print("[Simulator] Sending requests to API (service will match against rules)", flush=True)
    url = f"{api_url.rstrip('/')}/api/payment"
    results = []
    for i, r in enumerate(rules):
        rid = f"rule_{i+1:03d}"
        req = r.get("request", {})
        resp = r.get("response", {})
        expected_status = "Approved" if resp.get("status") == "approved" else "Rejected"
        try:
            resp_http = requests.post(url, json=req, headers={"Content-Type": "application/json"}, timeout=10)
            results.append({
                "id": rid,
                "description": str(req),
                "request": req,
                "status": resp_http.status_code,
                "response": resp_http.text,
                "error": None,
                "expected_status_str": expected_status,
            })
        except Exception as e:
            results.append({
                "id": rid,
                "description": str(req),
                "request": req,
                "status": None,
                "response": None,
                "error": str(e),
                "expected_status_str": expected_status,
            })
    st.session_state["simulator_results"] = results
    proj, asn = get_defect_config()
    defects = create_defects_for_status_mismatch(results, get_jira_client(), proj or "", asn)
    st.session_state["simulator_defects"] = defects
    st.rerun()

# Results
results = st.session_state.get("simulator_results", [])
defects = st.session_state.get("simulator_defects", [])

if results:
    st.subheader("Results")
    passed = sum(1 for r in results if r.get("expected_status_str") and _status_match(r))
    failed = len(results) - passed
    st.write(f"Ran **{len(results)}** rules · Passed: **{passed}** · Failed: **{failed}**")
    if defects:
        st.warning(f"**{len(defects)} defect(s) created**")
        for d in defects:
            st.markdown(f"- **{d.get('defect_key', '')}** — expected **{d.get('expected', '')}** got **{d.get('actual', '')}**")
    for r in results:
        exp = r.get("expected_status_str", "")
        actual = _get_actual_status(r)
        icon = "🟢" if exp and actual and exp.lower() == actual.lower() else "🔴"
        with st.expander(f"{icon} {r['id']} — expected {exp}, got {actual}"):
            col1, col2 = st.columns(2)
            with col1:
                st.json(r.get("request", {}))
            with col2:
                st.json(json.loads(r["response"])) if r.get("response") and not r.get("error") else st.error(r.get("error", ""))


def _get_actual_status(r: dict) -> str:
    if r.get("error"):
        return "error"
    resp = r.get("response")
    if not resp:
        return "unknown"
    try:
        data = json.loads(resp) if isinstance(resp, str) else resp
        s = data.get("status")
        return "Approved" if s == "approved" else ("Rejected" if s == "rejected" else (str(s) or "unknown"))
    except Exception:
        return "unknown"


def _status_match(r: dict) -> bool:
    exp = (r.get("expected_status_str") or "").lower()
    actual = _get_actual_status(r).lower()
    return exp == actual
