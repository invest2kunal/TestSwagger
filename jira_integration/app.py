"""Streamlit UI for Jira integration - fetch stories, auto-download YAML, build payloads."""

import datetime
import json
import sys
from pathlib import Path

# Ensure project root is on path so jira_integration can be imported
_WORKSPACE = Path(__file__).resolve().parents[1]  # workspace root (parent of jira_integration dir)
if str(_WORKSPACE) not in sys.path:
    sys.path.insert(0, str(_WORKSPACE))

import streamlit as st
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="Jira Swagger Integration", layout="wide")

from jira_integration.defect_creator import create_defects_for_mismatches
from jira_integration.jira_client import JiraClient, JiraStory
from jira_integration.payload_generator import build_and_save_payloads
from jira_integration.payload_runner import check_api_health, run_payloads
from jira_integration.report_html import generate_html_report
from jira_integration.swagger_downloader import download_yaml_attachments_to_folder

PROJECT_ROOT = _WORKSPACE
SAMPLE_YAML_DIR = PROJECT_ROOT / "jira_integration" / "sampleyaml"


def get_api_base_url() -> str:
    """Get API base URL from env or default."""
    import os
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    return os.getenv("PAYMENT_API_BASE_URL", "http://localhost:8081").strip()


def get_defect_config() -> tuple[str, str | None]:
    """Return (project_key, assignee_account_id). Assignee from JIRA_DEFECT_ASSIGNEE env."""
    import os
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
    project = os.getenv("JIRA_DEFECT_PROJECT", "").strip()
    assignee = os.getenv("JIRA_DEFECT_ASSIGNEE", "").strip() or None
    return (project, assignee)


def get_jira_client() -> JiraClient | None:
    """Create Jira client from environment variables."""
    import os
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
    base_url = os.getenv("JIRA_BASE_URL", "").strip()
    print("base_url--",base_url)
    email = os.getenv("JIRA_EMAIL", "").strip()
    api_token = os.getenv("JIRA_API_TOKEN", "").strip()
    print("base_url--",)
    if not all([base_url, email, api_token]):
        print("[Jira] Not configured - missing JIRA_BASE_URL, JIRA_EMAIL, or JIRA_API_TOKEN in .env", flush=True)
        return None
    print(f"[Jira] Using base URL: {base_url}", flush=True)
    return JiraClient(base_url, email, api_token)


st.title("Jira Story → Swagger & Payloads")

st.markdown(
    "Enter a Jira story key. The story is fetched automatically and YAML/Swagger attachments are downloaded to `jira_integration/sampleyaml`. "
    "Then click **Build payloads** to generate test payloads and save to `payment/{datetime}/`."
)

# Config section
with st.expander("Configuration", expanded=False):
    if get_jira_client() is None:
        st.warning(
            "Jira is not configured. Create a `.env` file in the project root with:\n\n"
            "```\nJIRA_BASE_URL=https://your-domain.atlassian.net\n"
            "JIRA_EMAIL=your-email@example.com\n"
            "JIRA_API_TOKEN=your-api-token\n"
            "```\n\n"
            "Create an API token at: https://id.atlassian.com/manage-profile/security/api-tokens"
        )
    else:
        st.success("Jira credentials loaded from `.env`")

# Story input - auto-fetch on entry
issue_key = st.text_input(
    "Jira Story Key",
    placeholder="e.g. PROJ-123",
    help="Enter key and press Enter. Story fetches automatically.",
    key="issue_key_input",
)

if issue_key:
    key = issue_key.strip()
    if "atlassian.net" in key or "jira" in key.lower():
        parts = key.rstrip("/").split("/")
        for p in reversed(parts):
            if "-" in p and any(c.isdigit() for c in p):
                key = p
                break

    cached = st.session_state.get("cached_story", {})
    story = cached.get(key)

    # Auto-fetch when key present and not cached
    if story is None:
        client = get_jira_client()
        if client:
            with st.spinner("Fetching story..."):
                story = client.fetch_issue(key)
            if story is None:
                st.error(f"Story not found: {key}")
            else:
                st.session_state.setdefault("cached_story", {})[key] = story
                # Auto-download YAML attachments to sampleyaml
                downloaded = download_yaml_attachments_to_folder(client, story, SAMPLE_YAML_DIR)
                st.session_state.setdefault("downloaded_yaml", {})[key] = [str(p) for p in downloaded]
                if downloaded:
                    st.success(f"Fetched **{story.key}** — {story.summary}. Downloaded {len(downloaded)} YAML/Swagger file(s) to `sampleyaml/`.")
                else:
                    st.success(f"Fetched **{story.key}** — {story.summary}. No YAML/Swagger attachments found.")

    if story:
        st.success(f"**{story.key}** — {story.summary}")
        col1, col2 = st.columns(2)
        with col1:
            st.write("**Status:**", story.status)
            st.write("**Type:**", story.issue_type)
        with col2:
            st.write("**Attachments:**", len(story.attachments))
            yaml_files = st.session_state.get("downloaded_yaml", {}).get(key, [])
            st.write("**Downloaded to sampleyaml:**", len(yaml_files))
            for p in yaml_files:
                st.caption(f"`{Path(p).name}`")

        # Run Everything: fetch → build → run in one go (no per-request UI)
        api_url = get_api_base_url()
        if st.button("🚀 Run Everything (fetch, build, run)", type="primary", key="run-everything-btn"):
            with st.spinner("Fetching story, building payloads, running tests..."):
                client = get_jira_client()
                if client:
                    downloaded = download_yaml_attachments_to_folder(client, story, SAMPLE_YAML_DIR)
                    st.session_state.setdefault("downloaded_yaml", {})[key] = [str(p) for p in downloaded]
                SAMPLE_YAML_DIR.mkdir(parents=True, exist_ok=True)
                out_dir = build_and_save_payloads(
                    specs_dir=SAMPLE_YAML_DIR,
                    story_description=story.description if story.description else None,
                )
                if out_dir:
                    st.session_state["last_payload_dir"] = str(out_dir)
                    payloads_file = Path(out_dir) / "payloads.json"
                    if payloads_file.exists() and check_api_health(api_url):
                        results = run_payloads(payloads_file, api_base_url=api_url)
                        st.session_state["run_results"] = results
                        st.session_state["run_api_url"] = api_url
                        proj, asn = get_defect_config()
                        defects = create_defects_for_mismatches(
                            results, get_jira_client(), proj or "", asn, story.key
                        )
                        st.session_state["run_defects"] = defects
                    elif not check_api_health(api_url):
                        st.error("Service is down. Start the API first.")
                else:
                    st.warning("No spec files to build payloads.")
            st.rerun()

        st.subheader("Story description")
        if story.description:
            st.info(
                "This description is parsed to extract acceptance criteria (e.g. 'if X reject'). "
                "One payload per criterion is generated. "
                "If it contains **Prompt : {instruction}**, AI executes that task (e.g. generate payloads)."
            )
            st.text_area(
                "Description (read from Jira)",
                value=story.description,
                height=200,
                disabled=True,
                key="story_description_display",
            )
        else:
            st.caption("No description — payloads and validation rules will use defaults.")

        st.divider()
        st.subheader("Build payloads")

        SAMPLE_YAML_DIR.mkdir(parents=True, exist_ok=True)
        spec_files = list(SAMPLE_YAML_DIR.glob("*.yaml")) + list(SAMPLE_YAML_DIR.glob("*.yml")) + list(SAMPLE_YAML_DIR.glob("*.json"))
        if spec_files:
            st.write(f"Found {len(spec_files)} spec file(s) in `sampleyaml/`: ", ", ".join(f.name for f in spec_files))
            if st.button("Build payloads", type="primary", key="build-payloads-btn"):
                out_dir = build_and_save_payloads(
                    specs_dir=SAMPLE_YAML_DIR,
                    story_description=story.description if story.description else None,
                )
                if out_dir:
                    st.session_state["last_payload_dir"] = str(out_dir)
                    st.rerun()

            if st.session_state.get("last_payload_dir"):
                out_dir = Path(st.session_state["last_payload_dir"])
                payloads_file = out_dir / "payloads.json"
                if payloads_file.exists():
                    st.success(f"Payloads saved to `{out_dir}/payloads.json`")
                    summary_file = out_dir / "build_summary.json"
                    if summary_file.exists():
                        summary = json.loads(summary_file.read_text(encoding="utf-8"))
                        src = summary.get("source", "")
                        src_note = " (parsed)" if src == "description" else (" (LLM)" if src == "llm" else (" (AI prompt)" if src == "prompt" else ""))
                        st.caption(
                            f"Build summary: {summary.get('acceptance_criteria_count', 0)} acceptance criteria → "
                            f"{summary.get('payloads_from_description', 0)} payloads{src_note}; "
                            f"validation rules → `{Path(summary.get('validation_rules_written', '')).name}`"
                        )
                        for pm in summary.get("prompt_messages", []):
                            st.caption(f"🤖 Prompt result: {pm}")
                    payloads_data = json.loads(payloads_file.read_text(encoding="utf-8"))
                    ac_payloads = payloads_data.get("acceptance_criteria", [])
                    if ac_payloads:
                        st.info(f"📋 **{len(ac_payloads)} payloads built from story description** (acceptance criteria)")
                        with st.expander("Payloads from acceptance criteria (from description)", expanded=True):
                            for p in ac_payloads:
                                st.markdown(f"- **{p.get('id', '')}**: {p.get('description', '')}")
                                st.json(p.get("payload", {}))
                    data = payloads_file.read_bytes()
                    st.download_button("Download payloads.json", data=data, file_name="payloads.json", key="dl-payloads")

                    st.divider()
                    st.subheader("Run payloads against API")
                    api_url = st.text_input("API base URL", value=get_api_base_url(), key="api_url_input")

                    # Health check status
                    if api_url:
                        is_up = check_api_health(api_url)
                        if is_up:
                            st.success(f"Service is up — {api_url}/api/status")
                        else:
                            st.error(f"Service is down — {api_url}/api/status")

                    # Retry panel: when defect was created, show timer and retry button
                    import time
                    defect_key = st.session_state.get("last_defect_key")
                    created_at = st.session_state.get("last_defect_created_at")
                    if defect_key and created_at:
                        elapsed = time.time() - created_at
                        remaining = max(0, 120 - elapsed)
                        if remaining > 0:
                            st_autorefresh(interval=2000, limit=None)  # Live countdown every 2 sec
                            mins = int(remaining // 60)
                            secs = int(remaining % 60)
                            st.warning(
                                f"**Defect {defect_key}** was created (service was down). "
                                f"Click **Check service & retry** below. If the service is back up within 2 minutes, "
                                f"the defect will be auto-closed. **{mins}m {secs}s** remaining."
                            )
                            if st.button("Check service & retry", key="retry-health-btn"):
                                if check_api_health(api_url):
                                    jira_client = get_jira_client()
                                    if jira_client:
                                        ok, err = jira_client.close_defect(defect_key)
                                        if ok:
                                            st.success(f"Service recovered. Closed defect **{defect_key}**.")
                                        else:
                                            st.error(f"Could not close defect: {err}")
                                else:
                                    st.error("Service is still down. Start the Spring Boot service and try again.")
                                st.session_state.pop("last_defect_key", None)
                                st.session_state.pop("last_defect_created_at", None)
                                st.rerun()
                        else:
                            st.info(f"Retry window expired for defect **{defect_key}**. The defect remains open in Jira.")
                            if st.button("Clear and continue", key="clear-defect-btn"):
                                st.session_state.pop("last_defect_key", None)
                                st.session_state.pop("last_defect_created_at", None)
                                st.rerun()

                    # Show defect config (when service down, we'll create in this project)
                    proj, asn = get_defect_config()
                    if proj:
                        st.caption(f"Defect target: project **{proj}**" + (f", assignee: {asn}" if asn else ""))

                    if st.button("Run payloads", type="primary", key="run-payloads-btn"):
                        if not check_api_health(api_url):
                            # Service down: create Jira defect
                            jira_client = get_jira_client()
                            project_key, assignee_id = get_defect_config()
                            if jira_client and project_key:
                                defect_key, err_msg = jira_client.create_defect(
                                    project_key=project_key,
                                    summary="Payment API service is down",
                                    description=f"Health check failed for {api_url}/api/status. The service did not respond.",
                                    assignee_account_id=assignee_id,
                                )
                                if defect_key:
                                    st.error(f"Service is down. Created Jira defect: **{defect_key}** — view in Jira.")
                                    st.session_state["last_defect_key"] = defect_key
                                    st.session_state["last_defect_created_at"] = __import__("time").time()
                                    st.info("Click **Check service & retry** above to retry. If service is back within 2 minutes, the defect will be auto-closed.")
                                else:
                                    st.error(f"Service is down. Failed to create Jira defect: {err_msg}")
                                    st.info(
                                        "Tip: JIRA_DEFECT_PROJECT must be the project **key** (e.g. MSS, PROJ), not the name. "
                                        "Find it in Jira: Project settings → Details → Key. "
                                        "JIRA_DEFECT_ASSIGNEE must be your Jira **account ID** (not email): Profile → Account ID."
                                    )
                            else:
                                st.error(
                                    "Service is down. To auto-create a Jira defect, set JIRA_DEFECT_PROJECT (and optionally JIRA_DEFECT_ASSIGNEE) in .env"
                                )
                        else:
                            # Service up: close defect if created within last 2 mins
                            import time
                            defect_key = st.session_state.get("last_defect_key")
                            created_at = st.session_state.get("last_defect_created_at")
                            if defect_key and created_at and (time.time() - created_at) <= 120:
                                jira_client = get_jira_client()
                                if jira_client:
                                    ok, err = jira_client.close_defect(defect_key)
                                    if ok:
                                        st.success(f"Service recovered. Closed Jira defect **{defect_key}**.")
                                    st.session_state.pop("last_defect_key", None)
                                    st.session_state.pop("last_defect_created_at", None)

                            # Run payloads with real-time display
                            st.markdown("**Live execution**")
                            live_placeholder = st.empty()
                            log_lines: list[tuple[str, dict]] = []

                            def on_each(req_info: dict, result: dict | None):
                                rid = req_info.get("id", "")
                                cat = req_info.get("category", "")
                                payload = req_info.get("request", {})
                                payload_str = json.dumps(payload, indent=2)
                                if result is None:
                                    print(f"\n[REQUEST]  {rid} ({cat})", flush=True)
                                    print(payload_str, flush=True)
                                else:
                                    log_lines.append((rid, result))
                                    status = result.get("status", "err")
                                    err = result.get("error")
                                    resp = result.get("response") or ""
                                    print(f"[RESPONSE] {rid} -> {status}" + (f" Error: {err}" if err else ""), flush=True)
                                    if resp:
                                        print(resp[:500] + ("..." if len(resp) > 500 else ""), flush=True)
                                with live_placeholder.container():
                                    if result is not None:
                                        st.markdown(f"**Latest: {rid}** — {result.get('status', result.get('error'))}")
                                        c1, c2 = st.columns(2)
                                        with c1:
                                            st.markdown("*Request*")
                                            st.code(payload_str, language="json")
                                        with c2:
                                            st.markdown("*Response*")
                                            if result.get("error"):
                                                st.error(result["error"])
                                            else:
                                                st.code((result.get("response") or "")[:500], language="json")
                                        st.markdown("---")
                                    for r_id, r in log_lines[-15:]:
                                        icon = "🔴" if r.get("error") else ("🟢" if r.get("status") == 200 else "🟡")
                                        st.caption(f"{icon} {r_id} — {r.get('status', r.get('error'))} — {r.get('description', '')[:50]}")

                            results = run_payloads(payloads_file, api_base_url=api_url, on_each=on_each)
                            st.session_state["run_results"] = results
                            st.session_state["run_api_url"] = api_url
                            proj, asn = get_defect_config()
                            defects = create_defects_for_mismatches(
                                results, get_jira_client(), proj or "", asn, key
                            )
                            st.session_state["run_defects"] = defects
                            st.rerun()

                    if st.session_state.get("run_results"):
                        results = st.session_state["run_results"]
                        api_url_run = st.session_state.get("run_api_url", "")
                        defects = st.session_state.get("run_defects", [])
                        passed = sum(1 for r in results if r.get("status") == 200)
                        failed = len(results) - passed

                        st.write(f"Ran **{len(results)}** payloads · Passed: **{passed}** · Failed: **{failed}**")
                        if defects:
                            created = sum(1 for d in defects if d.get("action") == "created")
                            updated = sum(1 for d in defects if d.get("action") == "updated")
                            closed = sum(1 for d in defects if d.get("action") == "closed")
                            parts = []
                            if created:
                                parts.append(f"{created} created")
                            if updated:
                                parts.append(f"{updated} updated")
                            if closed:
                                parts.append(f"{closed} closed")
                            st.warning(f"**{len(defects)} defect(s)** — {', '.join(parts)}")
                            with st.expander("Defects (consolidated list)", expanded=True):
                                for d in defects:
                                    action = d.get("action", "created")
                                    st.markdown(f"- **{d.get('defect_key', '')}** ({action}) — {d.get('result_id', '')}: expected `{d.get('expected_reason', '')}` got `{str(d.get('actual', ''))[:80]}`")
                        html_report = generate_html_report(results, api_url=api_url_run, defects=defects)
                        st.download_button(
                            "Download report as HTML",
                            data=html_report,
                            file_name=f"payload_report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.html",
                            mime="text/html",
                            key="dl-html-report",
                        )

                        for i, r in enumerate(results):
                            has_error = r.get("error") or (r.get("status") and r.get("status") >= 400)
                            icon = "🔴" if has_error else ("🟢" if r.get("status") == 200 else "🟡")
                            cat = r.get("category", "")
                            from_desc = " 📋 *from description*" if cat == "acceptance_criteria" else ""
                            with st.expander(f"{icon} {r['id']} ({cat}){from_desc} — {r.get('status', 'err')} — {r.get('description', '')[:50]}..."):
                                col_req, col_res = st.columns(2)
                                with col_req:
                                    st.markdown("**Request**")
                                    st.json(r.get("request", {}))
                                with col_res:
                                    st.markdown("**Response**")
                                    if r.get("error"):
                                        st.error(r["error"])
                                    elif r.get("response"):
                                        try:
                                            st.json(json.loads(r["response"]))
                                        except Exception:
                                            st.code(r["response"], language=None)
                                    else:
                                        st.code(str(r.get("status", "")), language=None)
        else:
            st.info("No YAML/JSON spec files in `sampleyaml/`. Download a story with YAML/Swagger attachments first.")
