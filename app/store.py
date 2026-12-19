"""Exact records: cases (JSON) plus session state and benchmark rows (SQLite). Also the money model."""
import json
import sqlite3
from contextlib import contextmanager

from . import config

CASES = {c["id"]: c for c in json.loads(config.CASES_PATH.read_text(encoding="utf-8"))}
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, case_id TEXT, stage INT, case_json TEXT, result TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS decisions(case_id TEXT, stage INT, action TEXT, reason TEXT, outcome_seen INT DEFAULT 0, PRIMARY KEY(case_id, stage));
CREATE TABLE IF NOT EXISTS writes(stage INT, doc TEXT, kind TEXT, case_id TEXT, action TEXT, item TEXT, PRIMARY KEY(stage, doc));
CREATE TABLE IF NOT EXISTS beliefs(id INTEGER PRIMARY KEY, stage INT, label TEXT, as_of TEXT, rules TEXT, backend TEXT);
CREATE TABLE IF NOT EXISTS results(arm TEXT, stage INT, case_id TEXT, action TEXT, failed INT, backend TEXT, PRIMARY KEY(arm, stage, case_id, backend));
CREATE TABLE IF NOT EXISTS rehearsal(stage INT, doc TEXT, item TEXT, PRIMARY KEY(stage, doc));
"""


@contextmanager
def db():
    con = sqlite3.connect(config.DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def backend() -> str:
    """Rehearsal and live numbers are stored under different names and never mixed."""
    return "rehearsal" if config.REHEARSAL else f"hindsight+{config.GROQ_MODEL}"


def public(case: dict) -> dict:
    return {k: v for k, v in case.items() if k not in ("truth", "past", "human_action", "human_reason")}


def past_cases() -> list[dict]:
    return [c for c in CASES.values() if c["past"]]


def unseen_cases() -> list[dict]:
    return [c for c in CASES.values() if not c["past"]]


def stage_as_of(stage: int) -> str:
    if stage == config.FRESH:
        return "2026-12-06"
    if stage in (40, config.LIVE):
        return "2026-12-06"  # every past outcome is in by then, no unseen case has opened
    return past_cases()[stage - 1]["opened"]


def decision(case_id: str, stage: int):
    with db() as con:
        row = con.execute("SELECT * FROM decisions WHERE case_id=? AND stage=?", (case_id, stage)).fetchone()
    return dict(row) if row else None


def ledger(stage: int) -> dict[str, dict]:
    """What is known about each case in this memory: verified outcome, or only a human opinion."""
    known = {}
    for c in past_cases()[:min(stage, 40)]:
        verified = c["truth"]["date"] <= stage_as_of(stage)
        known[c["id"]] = {"verified": verified, "action": c["truth"]["action"] if verified else c["human_action"],
                          "date": c["truth"]["date"] if verified else c["opened"], "opened": c["opened"]}
    with db() as con:
        rows = con.execute("SELECT * FROM writes WHERE stage=? ORDER BY kind='outcome'", (stage,)).fetchall()
    for r in rows:  # outcomes last: they outrank opinions
        when = json.loads(r["item"])["timestamp"][:10]
        known[r["case_id"]] = {"verified": r["kind"] == "outcome", "action": r["action"], "date": when, "opened": when}
    return known


def money(case: dict, action: str) -> dict:
    """Rupee effect of one action. Excess = bill minus usual bill."""
    right, excess = case["truth"]["action"], case["amount"] - case["usual_amount"]
    m = {"correct": int(action == right), "blocked_inr": 0, "blocked": 0, "wrong_release_inr": 0, "wrong_release": 0,
         "capital_released_inr": 0, "capital_stuck_inr": 0, "needless_visits": 0, "loss_inr": 0}
    if right == "RELEASE":
        m["capital_released_inr" if action == "RELEASE" else "capital_stuck_inr"] = case["amount"]
    elif action == "RELEASE":
        m.update(wrong_release=1, wrong_release_inr=excess, loss_inr=excess + config.COMPLAINT_COST)
    else:
        m.update(blocked=1, blocked_inr=excess)
    if action == "SITE_VISIT" and right != "SITE_VISIT":
        m.update(needless_visits=1, loss_inr=m["loss_inr"] + config.VISIT_COST)
    return m


def total(pairs) -> dict:
    out = {"cases": 0}
    for case, action in pairs:
        out["cases"] += 1
        for k, v in money(case, action).items():
            out[k] = out.get(k, 0) + v
    return out
