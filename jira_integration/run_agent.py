#!/usr/bin/env python3
"""
AI Agent: runs payloads for stories in the backlog on a schedule.
Read config from agent_config.json. Run with: python -m jira_integration.run_agent
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

# Add workspace root to path
_WORKSPACE = Path(__file__).resolve().parents[1]
if str(_WORKSPACE) not in sys.path:
    sys.path.insert(0, str(_WORKSPACE))

_CONFIG_PATH = Path(__file__).resolve().parent / "agent_config.json"
_SAMPLE_YAML = Path(__file__).resolve().parent / "sampleyaml"


def load_config() -> dict:
    if not _CONFIG_PATH.exists():
        return {"frequency_minutes": 5, "story_backlog": []}
    return json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))


def run_story(story_key: str) -> bool:
    """Fetch story, build payloads, run against API, create/update defects."""
    from dotenv import load_dotenv
    load_dotenv(_WORKSPACE / ".env")

    from jira_integration.jira_client import JiraClient
    from jira_integration.payload_generator import build_and_save_payloads
    from jira_integration.payload_runner import check_api_health, run_payloads
    from jira_integration.defect_creator import create_defects_for_mismatches
    from jira_integration.swagger_downloader import download_yaml_attachments_to_folder

    import os
    api_url = os.getenv("PAYMENT_API_BASE_URL", "http://localhost:8081").strip()
    project = os.getenv("JIRA_DEFECT_PROJECT", "").strip()
    assignee = os.getenv("JIRA_DEFECT_ASSIGNEE", "").strip() or None

    base_url = os.getenv("JIRA_BASE_URL", "").strip()
    email = os.getenv("JIRA_EMAIL", "").strip()
    api_token = os.getenv("JIRA_API_TOKEN", "").strip()
    if not all([base_url, email, api_token]):
        print(f"[Agent] Jira not configured, skipping {story_key}", flush=True)
        return False

    client = JiraClient(base_url, email, api_token)
    story = client.fetch_issue(story_key.strip())
    if not story:
        print(f"[Agent] Story {story_key} not found", flush=True)
        return False

    _SAMPLE_YAML.mkdir(parents=True, exist_ok=True)
    download_yaml_attachments_to_folder(client, story, _SAMPLE_YAML)

    out_dir = build_and_save_payloads(
        specs_dir=_SAMPLE_YAML,
        story_description=story.description or None,
    )
    if not out_dir:
        print(f"[Agent] No payloads for {story_key}", flush=True)
        return False

    payloads_file = Path(out_dir) / "payloads.json"
    if not payloads_file.exists():
        return False

    if not check_api_health(api_url):
        print(f"[Agent] API down at {api_url}, skipping run", flush=True)
        return False

    results = run_payloads(payloads_file, api_base_url=api_url)
    mapping_path = _SAMPLE_YAML / "defect_mapping.json"
    defects = create_defects_for_mismatches(
        results, client, project or "SCRUM", assignee, story_key,
        mapping_path=mapping_path,
    )
    passed = sum(1 for r in results if r.get("status") == 200)
    failed = len(results) - passed
    print(f"[Agent] {story_key}: {passed} passed, {failed} failed, {len(defects)} defects", flush=True)
    return True


def run_one_cycle() -> None:
    """Run all stories in backlog once."""
    config = load_config()
    backlog = config.get("story_backlog") or []
    if not backlog:
        print("[Agent] No stories in backlog.", flush=True)
        return
    for key in backlog:
        try:
            run_story(key)
        except Exception as e:
            print(f"[Agent] Error for {key}: {e}", flush=True)


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="AI Agent - run payloads for stories in backlog")
    parser.add_argument("--once", action="store_true", help="Run once and exit (no loop)")
    args = parser.parse_args()

    if args.once:
        run_one_cycle()
        return

    print("[Agent] Starting. Ctrl+C to stop.", flush=True)
    while True:
        config = load_config()
        freq = max(1, int(config.get("frequency_minutes", 5)))
        backlog = config.get("story_backlog") or []

        if not backlog:
            print(f"[Agent] No stories in backlog. Sleeping {freq} min.", flush=True)
        else:
            for key in backlog:
                try:
                    run_story(key)
                except Exception as e:
                    print(f"[Agent] Error for {key}: {e}", flush=True)

        print(f"[Agent] Sleeping {freq} minutes...", flush=True)
        try:
            time.sleep(freq * 60)
        except KeyboardInterrupt:
            print("[Agent] Stopped.", flush=True)
            break


if __name__ == "__main__":
    main()
