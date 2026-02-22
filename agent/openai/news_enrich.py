from __future__ import annotations

import json
from typing import List, Dict, Any

from openai import OpenAI

SYSTEM = """You are a market news analyst. Given today's headlines, produce STRICT JSON:
- summary: 6-10 bullets (string)
- sentiment: float in [-1,1] for risk assets (negative=risk-off)
- topics: object with weights ~summing to 1 (e.g., {"rates":0.3,"earnings":0.2,...})
Return only JSON.
"""

def enrich_headlines(headlines: List[str], model: str = "gpt-4.1-mini") -> Dict[str, Any]:
    client = OpenAI()
    input_text = "\n".join([f"- {h}" for h in headlines[:80]])

    # --- Path A: Newer SDK (Responses API) ---
    if hasattr(client, "responses"):
        resp = client.responses.create(
            model=model,
            input=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": input_text},
            ],
            # JSON-only output
            text={"format": {"type": "json_object"}},
        )
        raw = resp.output_text
        return json.loads(raw)

    # --- Path B: Older SDK (Chat Completions API) ---
    # Try JSON mode if available; otherwise rely on strict prompt.
    kwargs = {}
    # Some versions support response_format for JSON mode
    kwargs["response_format"] = {"type": "json_object"}

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": input_text},
        ],
        **kwargs,
    )

    raw = resp.choices[0].message.content
    # Robust parse if anything extra appears
    raw = raw.strip()
    if not raw.startswith("{"):
        raw = raw[raw.find("{") : raw.rfind("}") + 1]
    return json.loads(raw)