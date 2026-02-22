"""Generate HTML report for payload run results."""

from __future__ import annotations

import html
import json
from datetime import datetime
from typing import Any


def _json_pretty(obj: Any) -> str:
    try:
        return json.dumps(obj, indent=2, default=str)
    except Exception:
        return str(obj)


def _escape(s: str) -> str:
    return html.escape(s) if s else ""


def _defects_html(defects: list[dict[str, Any]] | None) -> str:
    if not defects:
        return ""
    items = "".join(
        f"<li><strong>{_escape(d.get('defect_key', ''))}</strong> — {_escape(d.get('result_id', ''))}: expected \"{_escape(d.get('expected_reason', ''))}\" got \"{_escape(d.get('actual', ''))[:100]}\"</li>"
        for d in defects
    )
    return f"<div class='defects-section' style='margin-bottom:24px'><h2>Defects created (expected ≠ actual)</h2><ul>{items}</ul></div>"


def generate_html_report(
    results: list[dict[str, Any]],
    api_url: str = "",
    defects: list[dict[str, Any]] | None = None,
) -> str:
    """Generate an HTML report showing request/response for each payload, with errors highlighted."""
    passed = sum(1 for r in results if r.get("status") == 200)
    failed = sum(1 for r in results if r.get("status") != 200 or r.get("error"))
    error_count = sum(1 for r in results if r.get("error"))

    rows = []
    for i, r in enumerate(results):
        has_error = r.get("error") or (r.get("status") and r.get("status") >= 400)
        row_class = "error-row" if has_error else ("success-row" if r.get("status") == 200 else "warning-row")
        status = r.get("status")
        status_str = str(status) if status is not None else "Error"
        status_badge = "error" if has_error else ("success" if status == 200 else "warning")

        request_str = _json_pretty(r.get("request", {}))
        response_str = r.get("response") or r.get("error") or "(no response)"
        if isinstance(response_str, str) and response_str.startswith("{"):
            try:
                response_str = _json_pretty(json.loads(response_str))
            except Exception:
                pass

        rows.append(f"""
        <tr class="{row_class}">
            <td>{i + 1}</td>
            <td><code>{_escape(r.get("id", ""))}</code></td>
            <td><span class="badge badge-{status_badge}">{_escape(status_str)}</span></td>
            <td><span class="badge badge-category">{_escape(r.get("category", ""))}</span></td>
            <td>{_escape(r.get("description", ""))}</td>
            <td><pre class="code-block">{_escape(request_str)}</pre></td>
            <td><pre class="code-block response-block">{_escape(response_str)}</pre></td>
            <td class="error-cell">{"<strong style='color:#c0392b'>" + _escape(str(r.get("error", ""))) + "</strong>" if r.get("error") else "—"}</td>
        </tr>
        """)

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Payload Run Report</title>
    <style>
        * {{ box-sizing: border-box; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 0; padding: 24px; background: #f5f6fa; }}
        h1 {{ color: #2c3e50; margin-bottom: 8px; }}
        .meta {{ color: #7f8c8d; font-size: 14px; margin-bottom: 24px; }}
        .summary {{ display: flex; gap: 16px; margin-bottom: 24px; flex-wrap: wrap; }}
        .summary-item {{ background: white; padding: 16px 24px; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
        .summary-item.passed {{ border-left: 4px solid #27ae60; }}
        .summary-item.failed {{ border-left: 4px solid #e74c3c; }}
        .summary-item.errors {{ border-left: 4px solid #c0392b; }}
        table {{ width: 100%; border-collapse: collapse; background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); border-radius: 8px; overflow: hidden; }}
        th, td {{ padding: 12px; text-align: left; border-bottom: 1px solid #ecf0f1; vertical-align: top; }}
        th {{ background: #34495e; color: white; font-weight: 600; }}
        tr:hover {{ background: #f8f9fa; }}
        .error-row {{ background: #fdedec !important; }}
        .success-row {{ background: #eafaf1 !important; }}
        .warning-row {{ background: #fef9e7 !important; }}
        .badge {{ display: inline-block; padding: 4px 10px; border-radius: 4px; font-size: 12px; font-weight: 600; }}
        .badge-success {{ background: #d5f4e6; color: #27ae60; }}
        .badge-warning {{ background: #fef5e7; color: #f39c12; }}
        .badge-error {{ background: #fadbd8; color: #c0392b; }}
        .badge-category {{ background: #e8eaf6; color: #3f51b5; }}
        .code-block {{ margin: 0; padding: 10px; background: #2c3e50; color: #ecf0f1; border-radius: 4px; font-size: 12px; overflow-x: auto; white-space: pre-wrap; word-break: break-all; max-width: 300px; max-height: 150px; overflow-y: auto; }}
        .response-block {{ max-width: 350px; }}
        .error-cell {{ color: #c0392b; font-weight: 500; }}
    </style>
</head>
<body>
    <h1>Payload Run Report</h1>
    <p class="meta">Generated: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")} | API: {_escape(api_url)}/api/payment</p>

    <div class="summary">
        <div class="summary-item"><strong>Total</strong><br>{len(results)}</div>
        <div class="summary-item passed"><strong>Passed (200)</strong><br>{passed}</div>
        <div class="summary-item failed"><strong>Failed (4xx/5xx)</strong><br>{failed - error_count}</div>
        <div class="summary-item errors"><strong>Errors (connection/timeout)</strong><br>{error_count}</div>
    </div>

    {_defects_html(defects)}

    <table>
        <thead>
            <tr>
                <th>#</th>
                <th>ID</th>
                <th>Status</th>
                <th>Category</th>
                <th>Description</th>
                <th>Request</th>
                <th>Response</th>
                <th>Error</th>
            </tr>
        </thead>
        <tbody>
        {chr(10).join(rows)}
        </tbody>
    </table>
</body>
</html>
"""
    return html_content
