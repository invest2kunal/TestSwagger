from __future__ import annotations
import requests

def send_slack(webhook_url: str, text: str) -> None:
    if not webhook_url:
        raise ValueError("Slack webhook_url is empty.")
    resp = requests.post(webhook_url, json={"text": text}, timeout=15)
    resp.raise_for_status()
