"""Text that goes into memory. Every agent in the benchmark reads exactly these documents."""
from . import config
from .store import past_cases, stage_as_of


def describe(c: dict) -> str:
    facts = [f"{c['customer']}, opened {c['opened']}."]
    if c.get("sector"):
        facts.append(f"Sector {c['sector']}.")
    if c.get("series"):
        facts.append(f"Meter series {c['series']}.")
    if c.get("ratio"):
        facts.append(f"Bill is {c['ratio']}x usual.")
    if c.get("amount"):
        facts.append(f"Amount INR {c['amount']}" + (f", usual INR {c['usual_amount']}." if c.get("usual_amount") else "."))
    return " ".join(facts) + f' {c["channel"]}: "{c["message"]}"'


def item(c, kind, when, content, context):
    return {"content": content, "context": context, "timestamp": f"{when}T09:00:00Z", "document_id": f"{c['id']}:{kind}",
            "metadata": {"case_id": c["id"], "kind": kind}, "tags": [f"kind:{kind}"]}


def decision_item(c, action, reason):
    return item(c, "decision", c["opened"], f"Case {c['id']}: {describe(c)} Analyst decision: {action}. Reason: {reason} "
                "Outcome not known yet.", "billing decision, outcome pending")


def outcome_item(c, action):
    t = c["truth"]
    verdict = "RIGHT" if action == t["action"] else "WRONG"
    return item(c, "outcome", t["date"], f"Verified outcome of case {c['id']}, {t['days_later']} days later. {describe(c)} "
                f"Finding: {t['text']} Analyst decision {action} was {verdict}. Correct action: {t['action']}.",
                "verified outcome, outranks analyst decisions")


def correction_item(c, agent_action, action, reason):
    return item(c, "correction", c["opened"], f"Human correction on case {c['id']}. {describe(c)} Agent proposed {agent_action}. "
                f"Analyst disagreed. Correct action: {action}. Analyst's rule: {reason}",
                "human correction, not yet a verified outcome")


def stage_items(stage: int) -> tuple[list[dict], str]:
    """Memory as it stood right after case N. Later outcomes are not included."""
    as_of, items = stage_as_of(stage), []
    for c in past_cases()[:min(stage, 40)]:
        items.append(decision_item(c, c["human_action"], c["human_reason"]))
        if c["truth"]["date"] <= as_of:
            items.append(outcome_item(c, c["human_action"]))
    return sorted(items, key=lambda x: x["timestamp"]), as_of


def as_memory(i: dict, relevance: float | None) -> dict:
    return {"text": i["content"], "type": "experience", "case_id": i["metadata"]["case_id"], "kind": i["metadata"]["kind"],
            "date": i["timestamp"][:10], "relevance": relevance}


def query_for(c: dict) -> str:
    return f"Verified causes and outcomes of similar suspicious bills. {describe(c)}"
