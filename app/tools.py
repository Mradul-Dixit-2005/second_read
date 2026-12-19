"""The four tools. They write to a local action log only: nothing is sent to a customer or crew.

The decisive tool IS the verdict. There is no separate text decision that could disagree with it.
"""
import json
import re

from .config import ACTIONS

PRECEDENT = {"type": "string", "description": "ID of the one supplied memory that decided this, like M2. Use 'none' if no memory decided it."}
CONFIDENCE = {"type": "integer", "minimum": 0, "maximum": 100}


def spec(name, description, props):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": {"bill_id": {"type": "string"}, **props}, "required": ["bill_id", *props]}}}


SPECS = {
    "release_bill_with_audit_log": spec("release_bill_with_audit_log", "Bill is genuine: release it.", {
        "confidence": CONFIDENCE, "rationale": {"type": "string", "description": "Max 30 words"}, "recalled_precedent": PRECEDENT}),
    "escalate_revenue_risk": spec("escalate_revenue_risk", "Hold bill for a cheap desk check: settings, records, or second reading.", {
        "amount_inr": {"type": "integer"}, "anomaly_type": {"type": "string", "description": "Likely cause, max 6 words"},
        "reason": {"type": "string", "description": "Max 30 words"}, "confidence": CONFIDENCE, "recalled_precedent": PRECEDENT}),
    "hold_and_dispatch_field_tech": spec("hold_and_dispatch_field_tech", "Hold bill and send a crew. Expensive: only for likely physical faults on site.", {
        "reason": {"type": "string", "description": "Max 30 words"}, "priority": {"type": "string", "enum": ["low", "normal", "high"]},
        "confidence": CONFIDENCE, "recalled_precedent": PRECEDENT}),
    "draft_customer_alert": spec("draft_customer_alert", "Draft a calm, specific message for the customer. A human sends it.", {
        "channel": {"type": "string", "enum": ["sms", "email"]},
        "message_body": {"type": "string", "description": "Max 45 words. No promises about refunds or dates. Match customer's language."}}),
}
VERDICT = {"release_bill_with_audit_log": "RELEASE", "escalate_revenue_risk": "HOLD", "hold_and_dispatch_field_tech": "SITE_VISIT"}
assert set(VERDICT.values()) == set(ACTIONS)


class ToolError(ValueError):
    pass


def validate(name: str, args, case: dict, known: set[str]) -> dict:
    """Checks a call and returns clean arguments. Message of ToolError goes back to the model."""
    if name not in SPECS:
        raise ToolError(f"unknown tool {name!r}. Use one of {list(SPECS)}")
    if not isinstance(args, dict):
        raise ToolError("arguments must be a JSON object")
    params = SPECS[name]["function"]["parameters"]
    missing = [p for p in params["required"] if args.get(p) in (None, "")]
    if missing:
        raise ToolError(f"missing arguments: {missing}")
    if args["bill_id"] != case["id"]:
        raise ToolError(f"bill_id must be {case['id']}")
    clean = {}
    for key, rule in params["properties"].items():
        value = args[key]
        if rule["type"] == "integer":
            try:
                value = int(float(value))
            except (TypeError, ValueError) as e:
                raise ToolError(f"{key} must be a number") from e
            if "maximum" in rule and not rule["minimum"] <= value <= rule["maximum"]:
                raise ToolError(f"{key} must be {rule['minimum']} to {rule['maximum']}")
        else:
            value = str(value).strip()[:600]
            if "enum" in rule and value not in rule["enum"]:
                raise ToolError(f"{key} must be one of {rule['enum']}")
        clean[key] = value
    if "amount_inr" in clean:
        clean["amount_inr"] = case.get("amount") or 0  # exact figure from ledger, never from the model
    if "recalled_precedent" in clean:
        p = clean["recalled_precedent"].strip("[]")
        if p.lower() != "none" and p not in known:
            raise ToolError(f"recalled_precedent {p!r} was not supplied. Use one of {sorted(known) or ['none']} or 'none'")
        clean["recalled_precedent"] = None if p.lower() == "none" else p
    return clean


def extract_calls(text: str) -> list[tuple[str, dict]]:
    """Rescues tool calls from malformed model output: code fences, <function=x> tags, prose around JSON,
    trailing commas, arguments given as a string."""
    if not text:
        return []
    text = re.sub(r",\s*([}\]])", r"\1", text)
    calls, decoder, pos = [], json.JSONDecoder(strict=False), 0
    while (start := text.find("{", pos)) >= 0:
        try:
            obj, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            pos = start + 1
            continue
        tag = re.search(r"<function=(\w+)>?\s*$", text[pos:start]) or re.search(r"\b(" + "|".join(SPECS) + r")\b\W*$", text[pos:start])
        pos = end
        name = obj.get("name") or obj.get("tool") or (tag.group(1) if tag else None)
        args = obj.get("arguments", obj.get("parameters", obj.get("args")))
        if args is None and tag:
            args = obj
        if isinstance(args, str):
            try:
                args = json.loads(re.sub(r",\s*([}\]])", r"\1", args), strict=False)
            except json.JSONDecodeError:
                continue
        if name in SPECS and isinstance(args, dict):
            calls.append((name, args))
        elif isinstance(obj.get("tool_calls"), list):
            for c in obj["tool_calls"]:
                calls += extract_calls(json.dumps(c.get("function", c) if isinstance(c, dict) else c))
    return calls
