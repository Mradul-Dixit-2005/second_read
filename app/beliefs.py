"""Beliefs: rules written by Hindsight reflect, then checked against the exact ledger.

Hindsight proposes pattern, action, end date and evidence. Code decides confidence and status,
so no confidence number on screen is invented by a model.
"""
import json
import re

from . import config
from .store import backend, db, ledger, stage_as_of

SCHEMA = {"type": "object", "required": ["rules"], "properties": {"rules": {"type": "array", "items": {
    "type": "object", "required": ["pattern", "action", "ended_on", "case_ids", "why"], "properties": {
        "pattern": {"type": "string", "description": "When this applies, max 14 words"},
        "action": {"type": "string", "enum": list(config.ACTIONS)},
        "ended_on": {"type": "string", "description": "YYYY-MM-DD if a fix ended this rule, else empty string"},
        "case_ids": {"type": "array", "items": {"type": "string"}, "description": "Cases that support this rule, like HB-1001"},
        "why": {"type": "string", "description": "Root cause in max 25 words"}}}}}}
QUERY = ("List the rules the recorded cases support for suspicious high bills, one rule per root cause, 3 to 9 rules. "
         "Verified outcomes outrank analyst decisions. If a repair, patch or fix changed the right action from some date, give TWO rules: "
         "the old one with ended_on set to the fix date, and the new one for cases after it. "
         "If only an analyst habit or human correction exists, still list it. Cite case IDs for every rule.")


def grade(raw: list[dict], stage: int) -> list[dict]:
    known, out = ledger(stage), []
    for r in raw:
        if r.get("action") not in config.ACTIONS:
            continue
        ended = r.get("ended_on") or ""
        ended = ended if re.fullmatch(r"\d{4}-\d\d-\d\d", ended) else ""
        ids = [i for i in dict.fromkeys(r.get("case_ids") or []) if i in known]
        facts = [known[i] for i in ids if known[i]["verified"]]
        yes = sum(f["action"] == r["action"] for f in facts)
        no = len(facts) - yes
        status = "EXPIRED" if ended else "ACTIVE" if yes >= 2 and yes > no else "FORMING"
        out.append({"pattern": str(r["pattern"]), "action": r["action"], "why": str(r.get("why", "")), "case_ids": ids, "ended_on": ended or None,
                    "verified_for": yes, "verified_against": no, "confidence": round(100 * (yes + 1) / (yes + no + 2)), "status": status})
    return out


def refresh(stage: int, label: str, as_of: str | None = None) -> list[dict]:
    from .memory import memory
    rules = grade(memory.raw_rules(stage), stage)
    if not rules:
        raise RuntimeError("Reflect returned no usable rules")
    with db() as con:
        con.execute("INSERT INTO beliefs(stage,label,as_of,rules,backend) VALUES(?,?,?,?,?)",
                    (stage, label, as_of or stage_as_of(stage), json.dumps(rules), backend()))
    return rules


def _where_backend() -> tuple[str, tuple]:
    if config.REHEARSAL:
        return "backend=?", (backend(),)
    return "(backend=? OR backend LIKE 'hindsight+%')", (backend(),)


def current(stage: int) -> list[dict]:
    clause, params = _where_backend()
    with db() as con:
        row = con.execute(f"SELECT rules FROM beliefs WHERE stage=? AND {clause} ORDER BY id DESC LIMIT 1", (stage, *params)).fetchone()
    return json.loads(row["rules"]) if row else []


def relevant(beliefs: list[dict], memories: list[dict]) -> list[dict]:
    """Beliefs that rest on at least one recalled case."""
    ids = {m["case_id"] for m in memories}
    return [b for b in beliefs if ids & set(b["case_ids"])]


def history() -> list[dict]:
    clause, params = _where_backend()
    with db() as con:
        rows = con.execute(f"SELECT * FROM beliefs WHERE {clause} ORDER BY id", params).fetchall()
    return [{**dict(r), "rules": json.loads(r["rules"])} for r in rows]
