"""
Use the Jira story description as a prompt to call OpenAI and generate test actions:
payloads and validation rules from acceptance criteria.

Supports explicit AI prompts: when story contains "Prompt : {instruction}" or "Prompt : instruction",
the AI performs that task (e.g. generate payloads, update rules).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Match "Prompt : {instruction}" or "Prompt : instruction" (rest of line or paragraph)
PROMPT_PATTERN_BRACES = re.compile(r"Prompt\s*:\s*\{([^}]*)\}", re.IGNORECASE | re.DOTALL)
PROMPT_PATTERN_LINE = re.compile(r"Prompt\s*:\s*(.+?)(?=\n\n|$)", re.IGNORECASE | re.DOTALL)


def extract_prompts_from_description(description: str) -> list[str]:
    """
    Extract instructions from story description that start with "Prompt : {...}" or "Prompt : ...".
    Returns list of instruction strings (stripped).
    """
    if not description or not description.strip():
        return []
    prompts: list[str] = []
    # First: braces format "Prompt : {instruction}"
    for m in PROMPT_PATTERN_BRACES.finditer(description):
        text = m.group(1).strip()
        if text:
            prompts.append(text)
    # Second: line format "Prompt : instruction" (only if no braces matched, or as fallback for remaining text)
    remaining = PROMPT_PATTERN_BRACES.sub("", description)
    for m in PROMPT_PATTERN_LINE.finditer(remaining):
        text = m.group(1).strip()
        if text:
            prompts.append(text)
    return prompts


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(_PROJECT_ROOT.parent / ".env")
    except ImportError:
        pass


def generate_actions_from_description(
    story_description: str,
    base_payload: dict[str, Any] | None = None,
    swagger_specs: list[dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """
    Call OpenAI with the story description and Swagger spec(s) as prompt to generate test payloads.

    Uses the Swagger attached to the story for the API schema, and the story description for
    acceptance criteria. Payloads conform to the Swagger schema and are driven by the description.

    Returns:
        (payloads, validation_rules)
        payloads: list of {"id": str, "description": str, "payload": dict}
        validation_rules: dict or None
    """
    _load_env()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    print("-----------OPENAI_API_KEY")
    print(os.getenv("JIRA_BASE_URL", "").strip())
    print(api_key)
    if not api_key:
        return [], None

    base = base_payload or {"amount": 10, "currency": "EUR", "paymentMethod": "paypal"}

    swagger_block = ""
    if swagger_specs:
        swagger_block = f"""
Swagger/OpenAPI spec(s) attached to the Jira story (use these for schema - fields, types, required):
{json.dumps(swagger_specs, indent=2)}
"""

    system_prompt = f"""You are a QA engineer. Generate test payloads by combining:
1. The Swagger/OpenAPI spec (attached to the Jira story) - defines the API schema, required fields, types
2. The story description - contains acceptance criteria describing what to test
{swagger_block}
For each acceptance criterion in the description, create a payload that:
- Conforms to the Swagger schema (same fields, types)
- Would trigger the rejection/behavior described in that criterion

Return ONLY valid JSON in this exact format (no markdown, no explanation):
{{
  "payloads": [
    {{"id": "ac_001", "description": "Brief description matching the AC", "payload": {{"amount": X, "currency": "USD", "paymentMethod": "paypal"}}}}
  ],
  "validation_rules": {{
    "currency_max_bytes": 4,
    "reject_payment_methods": ["rupee", "JCB"],
    "amount_must_be_positive": true
  }}
}}

Use exact values from the acceptance criteria (e.g. amount 1212121213 for "more than 1212121212", paymentMethod JCB for "JCB reject").
Ensure every payload matches the schema from the Swagger spec."""

    user_prompt = f"""Story description (acceptance criteria):

{story_description}
{f"Base payload for defaults: {json.dumps(base)}" if not swagger_specs else ""}

Generate payloads and validation_rules as JSON. Use the Swagger schema and the description together."""

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            print("[LLM] Empty response from model", flush=True)
            return [], None

        # Parse JSON (handle markdown code blocks if present)
        if text.startswith("```"):
            lines = text.split("\n")
            if lines[0].startswith("```json"):
                lines = lines[1:]
            elif lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() in ("```", ""):
                lines = lines[:-1]
            text = "\n".join(lines)
        try:
            data = json.loads(text)
        except json.JSONDecodeError as je:
            print(f"[LLM] Invalid JSON from model: {je}", flush=True)
            return [], None

        payloads = data.get("payloads", [])
        rules = data.get("validation_rules")
        if not isinstance(payloads, list):
            payloads = []
        for p in payloads:
            if not isinstance(p, dict):
                continue
            if "payload" not in p:
                p["payload"] = dict(base)
            # Ensure payload has required fields
            for k, v in base.items():
                if k not in p["payload"]:
                    p["payload"][k] = v

        return payloads, rules if isinstance(rules, dict) else None
    except Exception as e:
        print(f"[LLM] Failed to generate actions from description: {e}", flush=True)
        return [], None


def execute_prompt_task(
    instruction: str,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Execute an AI task from a story prompt (e.g. "Prompt : {Generate 5 edge case payloads}").
    context may include: story_description, swagger_specs, base_payload, all_payloads, etc.
    Returns: {"payloads": [...], "validation_rules": {...}, "message": "..."}
    """
    _load_env()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    print("-api_key-",api_key)
    if not api_key:
        return {"payloads": [], "validation_rules": None, "message": "OPENAI_API_KEY not set"}

    ctx = context or {}
    base_payload = ctx.get("base_payload") or {"amount": 10, "currency": "EUR", "paymentMethod": "paypal"}
    swagger_specs = ctx.get("swagger_specs") or []
    story_description = ctx.get("story_description") or ""

    swagger_block = ""
    if swagger_specs:
        swagger_block = f"\nRelevant Swagger/API schema:\n{json.dumps(swagger_specs, indent=2)[:4000]}"

    system_prompt = """You are a QA engineer working on a payment API test project.
The user will give you a task from a Jira story "Prompt : {...}" block. YOU MUST perform it and return payloads.

Payment API payloads have: amount (number), currency (string, e.g. EUR/USD), paymentMethod (string, e.g. paypal/card/MC1).
When the task asks for a specific paymentMethod (e.g. MC1, MC11), create a payload with that exact value.

Return valid JSON in this EXACT format (no markdown, no fences):
{
  "payloads": [
    {"id": "prompt_001", "description": "Brief description", "payload": {"amount": 10, "currency": "EUR", "paymentMethod": "MC1"}}
  ],
  "validation_rules": {},
  "message": "Brief summary of what was done"
}
- payloads: REQUIRED when the task asks to create payloads. Each item MUST have "payload" with amount, currency, paymentMethod.
- validation_rules: optional object
- message: REQUIRED string
Use the base payload for default values; override only the fields specified in the task (e.g. paymentMethod: "MC1").
Return ONLY the JSON."""
    user_prompt = f"""Task from story:
{instruction}
{swagger_block}
Story description (for context): {story_description[:1500] if story_description else "(none)"}
Base payload schema: {json.dumps(base_payload)}
Perform the task and return JSON."""

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            return {"payloads": [], "validation_rules": None, "message": "Empty AI response"}

        if text.startswith("```"):
            lines = text.split("\n")
            if lines[0].startswith("```json"):
                lines = lines[1:]
            elif lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() in ("```", ""):
                lines = lines[:-1]
            text = "\n".join(lines)

        try:
            data = json.loads(text)
        except json.JSONDecodeError as je:
            return {"payloads": [], "validation_rules": None, "message": f"AI returned invalid JSON: {je}"}

        payloads = data.get("payloads", [])
        if not isinstance(payloads, list):
            payloads = []
        normalized: list[dict[str, Any]] = []
        for p in payloads:
            if not isinstance(p, dict):
                continue
            # Accept nested "payload" or flat (amount/currency/paymentMethod at top level)
            if "payload" in p and isinstance(p["payload"], dict):
                pl = dict(base_payload)
                pl.update(p["payload"])
            elif any(k.lower() in {kk.lower() for kk in p} for k in ("amount", "currency", "paymentMethod")):
                pl = dict(base_payload)
                key_map = {k.lower(): k for k in ("amount", "currency", "paymentMethod")}
                for pk, pv in p.items():
                    if pk.lower() in key_map:
                        pl[key_map[pk.lower()]] = pv
            else:
                continue
            normalized.append({
                "id": p.get("id") or f"prompt_{len(normalized)+1:03d}",
                "description": p.get("description", "From prompt"),
                "payload": pl,
            })
        payloads = normalized

        rules = data.get("validation_rules") if isinstance(data.get("validation_rules"), dict) else None
        msg = data.get("message") or "Task completed"
        return {"payloads": payloads, "validation_rules": rules, "message": msg}
    except Exception as e:
        print(f"[LLM] execute_prompt_task failed: {e}", flush=True)
        return {"payloads": [], "validation_rules": None, "message": str(e)}
