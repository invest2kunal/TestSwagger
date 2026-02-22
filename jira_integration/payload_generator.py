"""
Generate test payloads (positive, negative, boundary) from Swagger/OpenAPI specs.
Includes acceptance-criteria-based and self-learning coverage expansion.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from .acceptance_criteria import (
    extract_acceptance_criteria,
    extract_validation_rules,
    payloads_from_acceptance_criteria,
)
from .coverage_learning import suggest_new_combinations
from .llm_actions import execute_prompt_task, extract_prompts_from_description, generate_actions_from_description

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_YAML_DIR = PROJECT_ROOT / "sampleyaml"


def load_spec(path: Path) -> dict[str, Any]:
    """Load Swagger/OpenAPI spec from JSON or YAML."""
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return yaml.safe_load(text)


def get_definitions(spec: dict) -> dict[str, Any]:
    """Get schema definitions (Swagger 2.0 or OpenAPI 3.x)."""
    return spec.get("definitions") or spec.get("components", {}).get("schemas") or {}


def resolve_ref(spec: dict, ref: str) -> dict[str, Any]:
    """Resolve $ref like #/definitions/PaymentRequest."""
    if not ref.startswith("#/"):
        return {}
    parts = ref.replace("#/", "").split("/")
    obj = spec
    for p in parts:
        obj = obj.get(p, {})
    return obj


def generate_payloads_from_schema(
    spec: dict,
    schema_name: str,
    definitions: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """
    Generate positive, negative, and boundary test payloads from a schema.
    Returns {"positive": [...], "negative": [...], "boundary": [...]}
    """
    defs = definitions or get_definitions(spec)
    schema = defs.get(schema_name)
    if not schema:
        schema = resolve_ref(spec, f"#/definitions/{schema_name}")
    if not schema:
        schema = resolve_ref(spec, f"#/components/schemas/{schema_name}")

    required = set(schema.get("required", []))
    props = schema.get("properties", {})
    examples = schema.get("example") or {}

    positive = []
    negative = []
    boundary = []

    # Build base valid payload from examples and types
    base_payload: dict[str, Any] = {}
    for name, prop in props.items():
        ex = prop.get("example")
        if ex is not None:
            base_payload[name] = ex
        elif prop.get("type") == "string":
            base_payload[name] = "example"
        elif prop.get("type") == "number":
            base_payload[name] = 10
        elif prop.get("type") == "integer":
            base_payload[name] = 1
        elif prop.get("type") == "boolean":
            base_payload[name] = True
        elif prop.get("type") == "array":
            base_payload[name] = []
        elif prop.get("type") == "object":
            base_payload[name] = {}

    # PaymentRequest-specific payloads (customized for known schema)
    if "amount" in props and "currency" in props and "paymentMethod" in props:
        positive = [
            {"id": "pos_001", "description": "Valid minimal (EUR, paypal)", "payload": {"amount": 10, "currency": "EUR", "paymentMethod": "paypal"}},
            {"id": "pos_002", "description": "Valid USD, card", "payload": {"amount": 100.50, "currency": "USD", "paymentMethod": "card"}},
            {"id": "pos_003", "description": "Zero amount", "payload": {"amount": 0, "currency": "EUR", "paymentMethod": "paypal"}},
            {"id": "pos_004", "description": "Small decimal", "payload": {"amount": 0.01, "currency": "USD", "paymentMethod": "card"}},
            {"id": "pos_005", "description": "Large amount", "payload": {"amount": 999999.99, "currency": "EUR", "paymentMethod": "card"}},
        ]
        negative = [
            {"id": "neg_001", "description": "Missing amount", "payload": {"currency": "EUR", "paymentMethod": "paypal"}},
            {"id": "neg_002", "description": "Missing currency", "payload": {"amount": 10, "paymentMethod": "paypal"}},
            {"id": "neg_003", "description": "Missing paymentMethod", "payload": {"amount": 10, "currency": "EUR"}},
            {"id": "neg_004", "description": "Empty body", "payload": {}},
            {"id": "neg_005", "description": "Amount as string", "payload": {"amount": "10", "currency": "EUR", "paymentMethod": "paypal"}},
            {"id": "neg_006", "description": "Negative amount", "payload": {"amount": -10, "currency": "EUR", "paymentMethod": "paypal"}},
            {"id": "neg_007", "description": "Empty currency", "payload": {"amount": 10, "currency": "", "paymentMethod": "paypal"}},
            {"id": "neg_008", "description": "Invalid paymentMethod", "payload": {"amount": 10, "currency": "EUR", "paymentMethod": "bitcoin"}},
        ]
        boundary = [
            {"id": "bnd_001", "description": "Min amount 0.01", "payload": {"amount": 0.01, "currency": "USD", "paymentMethod": "card"}},
            {"id": "bnd_002", "description": "Amount exactly zero", "payload": {"amount": 0, "currency": "EUR", "paymentMethod": "paypal"}},
            {"id": "bnd_003", "description": "Amount -0.01", "payload": {"amount": -0.01, "currency": "EUR", "paymentMethod": "paypal"}},
            {"id": "bnd_004", "description": "Large float", "payload": {"amount": 999999999.99, "currency": "USD", "paymentMethod": "card"}},
            {"id": "bnd_005", "description": "Currency with spaces", "payload": {"amount": 10, "currency": " EUR ", "paymentMethod": "paypal"}},
            {"id": "bnd_006", "description": "Very long paymentMethod", "payload": {"amount": 10, "currency": "EUR", "paymentMethod": "x" * 1000}},
        ]

    return {"positive": positive, "negative": negative, "boundary": boundary}


def build_and_save_payloads(
    specs_dir: Path | None = None,
    story_description: str | None = None,
    include_learnings: bool = True,
) -> Path | None:
    """
    Build payloads from all YAML/JSON specs in specs_dir and save to output_dir.
    If output_dir is None, uses payment/{datetime}/ relative to PROJECT_ROOT parent.
    Returns the output directory path or None if no specs found.
    """
    import datetime

    specs_dir = specs_dir or SAMPLE_YAML_DIR
    specs_dir = Path(specs_dir)
    if not specs_dir.exists():
        return None

    # Save to payment/{YYYY-MM-DD_HH-MM-SS}/
    dt = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    base = PROJECT_ROOT.parent  # workspace root
    out_dir = Path(base) / "payment" / dt
    out_dir.mkdir(parents=True, exist_ok=True)

    spec_extensions = (".yaml", ".yml", ".json")
    spec_files = [
        f for f in specs_dir.iterdir()
        if f.is_file() and f.suffix.lower() in spec_extensions
        and f.name != "validation_rules.json"
    ]
    if not spec_files:
        return None

    all_payloads: dict[str, list] = {"positive": [], "negative": [], "boundary": []}
    base_payload = {"amount": 10, "currency": "EUR", "paymentMethod": "paypal"}

    # Load Swagger specs (attached to the story, downloaded to sampleyaml)
    swagger_specs: list[dict[str, Any]] = []
    for spec_path in spec_files:
        try:
            spec = load_spec(spec_path)
            swagger_specs.append(spec)
            defs = get_definitions(spec)
            schema_names = list(defs.keys()) if defs else []
            for name in schema_names:
                payloads = generate_payloads_from_schema(spec, name, defs)
                for k in all_payloads:
                    all_payloads[k].extend(payloads[k])
        except Exception:
            continue

    # Acceptance criteria: parse story description to generate payloads (reliable, no LLM dependency)
    criteria: list[str] = []
    ac_payloads: list[dict[str, Any]] = []
    prompt_messages: list[str] = []
    source: str = "none"
    rules: dict[str, Any] = {
        "currency_max_bytes": 4,
        "reject_payment_methods": ["rupee"],
        "amount_must_be_positive": True,
    }

    if story_description:
        # Primary: parse "if X reject" conditions from description → build payloads
        criteria = extract_acceptance_criteria(story_description)
        if criteria:
            ac_payloads = payloads_from_acceptance_criteria(criteria, base_payload)
            clauses = [c if isinstance(c, str) else c[0] for c in criteria]
            rules = extract_validation_rules(clauses)
            source = "description"
            print(f"[Build] Parsed {len(criteria)} criteria from story → {len(ac_payloads)} payloads", flush=True)

        # Optional: LLM can add more if available
        if not ac_payloads:
            llm_payloads, llm_rules = generate_actions_from_description(
                story_description, base_payload, swagger_specs=swagger_specs
            )
            if llm_payloads:
                ac_payloads = llm_payloads
                if llm_rules:
                    rules = llm_rules
                source = "llm"
                print(f"[Build] LLM generated {len(ac_payloads)} payloads from description+Swagger", flush=True)

        # Prompt : {...} blocks — execute AI task from story
        prompts_found = extract_prompts_from_description(story_description)
        if prompts_found:
            print(f"[Build] Found {len(prompts_found)} Prompt block(s) in story", flush=True)
        for prompt_text in prompts_found:
            result = execute_prompt_task(
                prompt_text,
                context={
                    "story_description": story_description,
                    "swagger_specs": swagger_specs,
                    "base_payload": base_payload,
                    "all_payloads": all_payloads,
                },
            )
            if result.get("payloads"):
                for i, p in enumerate(result["payloads"]):
                    if isinstance(p, dict) and p.get("payload"):
                        p_id = p.get("id") or f"prompt_{len(ac_payloads) + i + 1:03d}"
                        ac_payloads.append({
                            "id": p_id,
                            "description": p.get("description", f"From Prompt: {prompt_text[:50]}..."),
                            "payload": p["payload"],
                            "expected_status_str": p.get("expected_status_str", "Approved"),
                        })
            if result.get("validation_rules"):
                rules.update(result["validation_rules"])
            if result.get("message"):
                prompt_messages.append(result["message"])
            if result.get("payloads") or result.get("validation_rules"):
                source = source or "prompt"
                print(f"[Build] Prompt task: {result.get('message', 'done')} — {len(result.get('payloads', []))} payloads", flush=True)
            elif result.get("message") and "not set" in result.get("message", ""):
                print(f"[Build] Prompt skipped: {result['message']}", flush=True)

        if ac_payloads:
            all_payloads.setdefault("acceptance_criteria", []).extend(ac_payloads)

    # Write validation rules for Spring Boot
    rules_path = specs_dir / "validation_rules.json"
    rules_path.write_text(json.dumps(rules, indent=2), encoding="utf-8")

    # Self-learning: suggest new combinations for coverage expansion
    if include_learnings:
        suggested = suggest_new_combinations(all_payloads, base_payload)
        if suggested:
            all_payloads.setdefault("learned", []).extend(suggested)

    out_file = out_dir / "payloads.json"
    out_file.write_text(json.dumps(all_payloads, indent=2), encoding="utf-8")

    # Save build summary (criteria count, AC payload count, source) for UI
    ac_count = len(all_payloads.get("acceptance_criteria", []))
    summary = {
        "acceptance_criteria_count": len(criteria) or ac_count,
        "payloads_from_description": ac_count,
        "validation_rules_written": str(rules_path),
        "source": source,
        "prompt_messages": prompt_messages,
    }
    (out_dir / "build_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return out_dir


def main():
    """Generate and save payloads from sampleyaml into payment/{datetime}/."""
    out_dir = build_and_save_payloads()
    if out_dir:
        print(f"Wrote payloads to {out_dir}/payloads.json")
    else:
        print("No spec files found in sampleyaml")
