"""Download Swagger/OpenAPI files from Jira stories."""

from __future__ import annotations

import tempfile
from pathlib import Path

from .jira_client import AttachmentInfo, JiraClient, JiraStory


def save_swagger(
    client: JiraClient,
    story: JiraStory,
    attachment: AttachmentInfo | None,
    url: str | None,
    output_dir: Path | None = None,
) -> tuple[Path, bytes] | None:
    """
    Download a Swagger file from Jira attachment or URL and save to output_dir.
    If output_dir is None, uses a temporary folder.
    Returns (filepath, content) or None on failure.
    """
    if attachment:
        content = client.download_attachment(attachment.content_url)
        filename = attachment.filename
    elif url:
        content = client.download_from_url(url)
        filename = url.split("/")[-1].split("?")[0] or "swagger.json"
    else:
        return None

    if output_dir is None:
        output_dir = Path(tempfile.gettempdir()) / "jira_swagger" / story.key
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    filepath = output_dir / filename
    filepath.write_bytes(content)
    return (filepath, content)


def download_attachment(
    client: JiraClient,
    attachment: AttachmentInfo,
    story_key: str,
    output_dir: Path | None = None,
) -> tuple[Path, bytes] | None:
    """Download any attachment and save to output_dir (or temp if None). Returns (path, bytes) or None."""
    content = client.download_attachment(attachment.content_url)
    if output_dir is None:
        output_dir = Path(tempfile.gettempdir()) / "jira_swagger" / story_key
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    filepath = output_dir / attachment.filename
    filepath.write_bytes(content)
    return (filepath, content)


def is_yaml_or_swagger(filename: str) -> bool:
    """Check if file is YAML or Swagger/OpenAPI spec."""
    if not filename:
        return False
    lower = filename.lower()
    if lower.endswith((".yaml", ".yml")):
        return True
    if lower.endswith(".json"):
        return any(x in lower for x in ("swagger", "openapi", "api-spec"))
    return False


def download_yaml_attachments_to_folder(
    client: JiraClient,
    story: JiraStory,
    output_dir: Path,
) -> list[Path]:
    """Download all YAML/Swagger attachments from story into output_dir. Returns list of saved paths."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for att in story.attachments:
        if is_yaml_or_swagger(att.filename):
            result = download_attachment(client, att, story.key, output_dir=output_dir)
            if result:
                saved.append(result[0])
    for url in story.swagger_urls:
        result = save_swagger(client, story, None, url, output_dir=output_dir)
        if result:
            saved.append(result[0])
    return saved
