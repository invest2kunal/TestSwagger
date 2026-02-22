"""Jira REST API client for fetching issues and attachments."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests


@dataclass
class AttachmentInfo:
    id: str
    filename: str
    content_url: str
    size: int
    mime_type: str


@dataclass
class JiraStory:
    key: str
    summary: str
    description: str
    status: str
    issue_type: str
    attachments: list[AttachmentInfo]
    swagger_attachments: list[AttachmentInfo]
    swagger_urls: list[str]


SWAGGER_EXTENSIONS = (".json", ".yaml", ".yml")
SWAGGER_NAMES = ("swagger", "openapi", "api-spec")
SWAGGER_URL_PATTERN = re.compile(
    r"https?://[^\s\"'<>]+(swagger|openapi)\.(json|yaml|yml)",
    re.IGNORECASE,
)


class JiraClient:
    def __init__(self, base_url: str, email: str, api_token: str):
        self.base_url = base_url.rstrip("/")
        self.auth = base64.b64encode(
            f"{email}:{api_token}".encode("utf-8")
        ).decode("utf-8")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Basic {self.auth}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def fetch_issue(self, issue_key: str) -> JiraStory | None:
        """Fetch a Jira issue and return story details with attachments."""
        url = f"{self.base_url}/rest/api/3/issue/{issue_key.strip()}"
        params = {"fields": "summary,description,status,issuetype,attachment"}
        print(f"[Jira] Fetching issue: {url}", flush=True)
        try:
            resp = requests.get(url, headers=self._headers(), params=params, timeout=30)
            print(f"[Jira] Response status: {resp.status_code}", flush=True)
            if resp.status_code == 404:
                print(f"[Jira] Issue not found: {issue_key}", flush=True)
                return None
            if resp.status_code >= 400:
                print(f"[Jira] Error: {resp.status_code} - {resp.text[:500]}", flush=True)
                resp.raise_for_status()
            print(f"[Jira] Fetched issue successfully", flush=True)
        except requests.exceptions.RequestException as e:
            print(f"[Jira] Connection/request failed: {e}", flush=True)
            if hasattr(e, "response") and e.response is not None:
                try:
                    print(f"[Jira] Response body: {e.response.text[:500]}", flush=True)
                except Exception:
                    pass
            raise

        data = resp.json()
        fields = data.get("fields", {})

        # Extract description text from ADF (Atlassian Document Format)
        description = self._extract_text_from_adf(fields.get("description"))

        all_attachments: list[AttachmentInfo] = []
        swagger_attachments: list[AttachmentInfo] = []
        swagger_urls: list[str] = []

        for att in fields.get("attachment", []):
            info = AttachmentInfo(
                id=att.get("id", ""),
                filename=att.get("filename", ""),
                content_url=att.get("content", ""),
                size=att.get("size", 0),
                mime_type=att.get("mimeType", "application/octet-stream"),
            )
            all_attachments.append(info)
            if self._is_swagger_file(info.filename):
                swagger_attachments.append(info)

        # Parse Swagger URLs from description
        if description:
            for match in SWAGGER_URL_PATTERN.finditer(description):
                swagger_urls.append(match.group(0))

        return JiraStory(
            key=data.get("key", ""),
            summary=fields.get("summary", ""),
            description=description,
            status=fields.get("status", {}).get("name", "Unknown"),
            issue_type=fields.get("issuetype", {}).get("name", "Unknown"),
            attachments=all_attachments,
            swagger_attachments=swagger_attachments,
            swagger_urls=swagger_urls,
        )

    def download_attachment(self, content_url: str) -> bytes:
        """Download attachment content from Jira."""
        print(f"[Jira] Downloading attachment: {content_url[:80]}...", flush=True)
        try:
            resp = requests.get(content_url, headers=self._headers(), timeout=60)
            if resp.status_code >= 400:
                print(f"[Jira] Download failed: {resp.status_code}", flush=True)
            resp.raise_for_status()
            return resp.content
        except Exception as e:
            print(f"[Jira] Download error: {e}", flush=True)
            raise

    def download_from_url(self, url: str) -> bytes:
        """Download file from a public URL (e.g. Swagger URL from description)."""
        resp = requests.get(url, timeout=60)
        resp.raise_for_status()
        return resp.content

    def _is_swagger_file(self, filename: str) -> bool:
        if not filename:
            return False
        lower = filename.lower()
        return any(lower.endswith(ext) for ext in SWAGGER_EXTENSIONS) and any(
            name in lower for name in SWAGGER_NAMES
        )

    def create_defect(
        self,
        project_key: str,
        summary: str,
        description: str,
        assignee_account_id: str | None = None,
    ) -> tuple[str | None, str | None]:
        """
        Create a Bug/defect in Jira.
        project_key must be the Jira project KEY (e.g. MSS, PROJ), not the project name.
        assignee_account_id must be Jira account ID (not email) — get it from your Jira profile.
        Returns (issue_key, error_message). Success: (key, None). Failure: (None, "error details").
        """
        url = f"{self.base_url}/rest/api/3/issue"
        project_key = project_key.strip()

        body: dict[str, Any] = {
            "fields": {
                "project": {"key": project_key},
                "summary": summary,
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [{"type": "paragraph", "content": [{"type": "text", "text": description}]}],
                },
                "issuetype": {"name": "Bug"},
            }
        }
        if assignee_account_id and "@" not in assignee_account_id:
            body["fields"]["assignee"] = {"accountId": assignee_account_id.strip()}

        print(f"[Jira] Creating defect in project {project_key}: {url}", flush=True)
        try:
            resp = requests.post(url, json=body, headers=self._headers(), timeout=30)
            print(f"[Jira] Create defect response: {resp.status_code}", flush=True)
            if resp.status_code >= 400:
                err = resp.json() if resp.text else {}
                msg = err.get("errorMessages", [err.get("errors", {})])
                err_str = str(msg) if msg else resp.text
                print(f"[Jira] Create defect failed: {err_str}", flush=True)
                return None, err_str
            key = resp.json().get("key")
            print(f"[Jira] Defect created: {key}", flush=True)
            return key, None
        except Exception as e:
            print(f"[Jira] Create defect error: {e}", flush=True)
            return None, str(e)

    def add_comment(self, issue_key: str, comment_text: str) -> tuple[bool, str | None]:
        """
        Add a comment to a Jira issue.
        Returns (success, error_message).
        """
        url = f"{self.base_url}/rest/api/3/issue/{issue_key.strip()}/comment"
        body: dict[str, Any] = {
            "body": {
                "type": "doc",
                "version": 1,
                "content": [{"type": "paragraph", "content": [{"type": "text", "text": comment_text}]}],
            }
        }
        try:
            resp = requests.post(url, json=body, headers=self._headers(), timeout=15)
            if resp.status_code >= 400:
                return False, resp.text
            return True, None
        except Exception as e:
            return False, str(e)

    def close_defect(self, issue_key: str) -> tuple[bool, str | None]:
        """
        Transition a Jira issue to Done/Closed.
        Returns (success, error_message).
        """
        url = f"{self.base_url}/rest/api/3/issue/{issue_key.strip()}/transitions"
        print(f"[Jira] Closing defect: {issue_key}", flush=True)
        try:
            resp = requests.get(url, headers=self._headers(), timeout=10)
            print(f"[Jira] Transitions response: {resp.status_code}", flush=True)
            if resp.status_code >= 400:
                print(f"[Jira] Close defect failed: {resp.text[:300]}", flush=True)
                return False, resp.text
            data = resp.json()
            transitions = data.get("transitions", [])
            done_id = None
            for t in transitions:
                name = (t.get("name") or "").lower()
                if name in ("done", "closed", "resolve", "resolved"):
                    done_id = t.get("id")
                    break
            if not done_id and transitions:
                done_id = transitions[0].get("id")
            if not done_id:
                return False, "No transition available"
            resp2 = requests.post(
                url,
                json={"transition": {"id": done_id}},
                headers=self._headers(),
                timeout=10,
            )
            if resp2.status_code >= 400:
                return False, resp2.text
            print(f"[Jira] Defect closed: {issue_key}", flush=True)
            return True, None
        except Exception as e:
            print(f"[Jira] Close defect error: {e}", flush=True)
            return False, str(e)

    def _extract_text_from_adf(self, node: Any) -> str:
        """Extract plain text from Atlassian Document Format, preserving line structure for acceptance criteria parsing."""
        if node is None:
            return ""
        if isinstance(node, str):
            return node
        if not isinstance(node, dict):
            return ""

        node_type = node.get("type", "")
        content = node.get("content", [])

        # Inline text node
        if "text" in node:
            return node["text"]

        # Line break
        if node_type == "hardBreak":
            return "\n"

        blocks: list[str] = []
        for i, child in enumerate(content):
            if not isinstance(child, dict):
                continue
            child_type = child.get("type", "")
            text = self._extract_text_from_adf(child)
            if not text:
                continue
            # Bullet/ordered list items: prefix with "- " so acceptance criteria parser finds them
            if child_type == "listItem":
                text = "- " + text.replace("\n", "\n  ")
            blocks.append(text)

        if node_type in ("bulletList", "orderedList"):
            return "\n".join(blocks)
        if node_type == "doc":
            return "\n\n".join(blocks)
        # paragraph, heading, listItem content, etc.: join inline with space, blocks with newline
        return "\n".join(blocks) if blocks else ""
