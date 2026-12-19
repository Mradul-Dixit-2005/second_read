"""HTTP API + static UI. Run: uvicorn app.main:app --port 8000"""
import json
import logging
import re
import uuid
from contextlib import asynccontextmanager
from datetime import date
from enum import IntEnum
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import beliefs, config
from .agent import judge, showdown
from .documents import correction_item, decision_item, outcome_item
from .evaluate import main as run_benchmark
from .evaluate import report, team_loss
from .memory import memory
from .seed import seed
from .store import CASES, db, decision, money, public, total, unseen_cases

log = logging.getLogger("secondread")
quiet = lambda *_: None
Action = Literal["RELEASE", "HOLD", "SITE_VISIT"]
Stage = IntEnum("Stage", {f"S{s}": s for s in config.STAGES})
reflecting: dict[int, str] = {}  # stage -> running | done | failed


@asynccontextmanager
async def lifespan(_):
    if config.REHEARSAL and config.MEMORY_BACKEND == "rehearsal" and not beliefs.history():
        for s in config.STAGES:
            seed(s, quiet)
        if config.LLM_BACKEND == "rehearsal":
            run_benchmark(log=quiet, save=False)
    yield


app = FastAPI(title="SecondRead", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=config.ROOT / "static"), name="static")


class StageBody(BaseModel):
    stage: Stage


class JudgeBody(StageBody):
    use_memory: bool = True


class DecideBody(StageBody):
    action: Action
    reason: str = Field(default="", max_length=300)


class CustomBody(BaseModel):
    text: str = Field(min_length=8, max_length=2000)
    amount: int | None = Field(default=None, ge=1, le=100_000_000)
    usual_amount: int | None = Field(default=None, ge=1, le=100_000_000)
    stage: Stage = Stage(config.LIVE)


class OverrideBody(BaseModel):
    run_id: str
    action: Action
    reason: str = Field(min_length=4, max_length=300)


@app.exception_handler(Exception)
async def service_error(_, exc):
    log.exception("Request failed")
    return JSONResponse(status_code=502, content={"detail": f"Memory or model service failed ({type(exc).__name__}). Check server log."})


def get_case(case_id):
    c = CASES.get(case_id)
    if not c or c["past"]:
        raise HTTPException(404, "Case not found")
    return c


def writable(stage):
    if stage not in config.WRITABLE:
        raise HTTPException(409, "This memory is a read-only snapshot. Switch to Fresh or Live to act.")


def outcome_view(c, action):
    t = c["truth"]
    return {"was_right": action == t["action"], "correct_action": t["action"], "text": t["text"], "date": t["date"],
            "days_later": t["days_later"], "money": money(c, action)}


def write(stage, item, action) -> dict:
    """Retain in memory first; log locally only if that worked."""
    memory.retain(stage, [item])
    meta = item["metadata"]
    with db() as con:
        con.execute("INSERT OR REPLACE INTO writes VALUES(?,?,?,?,?,?)",
                    (stage, item["document_id"], meta["kind"], meta["case_id"], action, json.dumps(item)))
    return {"document_id": item["document_id"], "kind": meta["kind"], "text": item["content"], "date": item["timestamp"][:10]}


def save_run(case, stage, result) -> dict:
    run_id = uuid.uuid4().hex[:12]
    with db() as con:
        con.execute("INSERT INTO runs(id,case_id,stage,case_json,result) VALUES(?,?,?,?,?)",
                    (run_id, case["id"], stage, json.dumps(case), json.dumps(result)))
    return {"run_id": run_id, "case": public(case), **result}


def last_run(case_id, stage):
    with db() as con:
        row = con.execute("SELECT * FROM runs WHERE case_id=? AND stage=? ORDER BY rowid DESC LIMIT 1", (case_id, stage)).fetchone()
    return json.loads(row["result"]) if row else None


def reflect_now(stage: int, label: str):
    reflecting[stage] = "running"
    try:
        beliefs.refresh(stage, label, date.today().isoformat())
        reflecting[stage] = "done"
    except Exception:
        log.exception("Reflect failed")
        reflecting[stage] = "failed"


def read_numbers(text: str) -> dict:
    """Amount, usual amount and multiplier if the text states them clearly. Otherwise left unknown."""
    cash = r"(?:₹|rs\.?|inr)\s*([\d,]{3,})"
    usual = re.search(r"(?:usual(?:ly)?|normal(?:ly)?|pehle|average|earlier)\D{0,20}?([\d,]{3,})", text, re.I)
    usual_n = int(usual.group(1).replace(",", "") or 0) if usual else None
    amounts = [int(m.replace(",", "") or 0) for m in re.findall(cash, text, re.I)]
    amount = next((a for a in amounts if a and a != usual_n), None)
    times = re.search(r"(\d+(?:\.\d+)?)\s*(?:x\b|times|guna)", text, re.I)
    return {"amount": amount, "usual_amount": usual_n or None, "ratio": float(times.group(1)) if times else None}


@app.get("/")
def index():
    return FileResponse(config.ROOT / "static" / "index.html")


@app.get("/api/state")
def state(stage: Stage = Stage(config.LIVE)):
    cases = []
    for c in unseen_cases():
        d = decision(c["id"], stage)
        cases.append({**public(c), "decision": d, "outcome": outcome_view(c, d["action"]) if d and d["outcome_seen"] else None})
    return {"rehearsal": config.REHEARSAL, "memory_backend": config.MEMORY_BACKEND, "llm_backend": config.LLM_BACKEND,
            "model": config.GROQ_MODEL, "actions": config.ACTIONS, "writable": stage in config.WRITABLE,
            "seeded": bool(beliefs.history()), "cases": cases}


@app.get("/api/evidence/{case_id}")
def evidence(case_id: str):
    c = CASES.get(case_id)
    if not c or not c["past"]:
        raise HTTPException(404, "Past case not found")
    return {**public(c), "human_action": c["human_action"], "human_reason": c["human_reason"], "outcome": outcome_view(c, c["human_action"])}


@app.post("/api/cases/{case_id}/judge")
def judge_case(case_id: str, body: JudgeBody):
    return judge(get_case(case_id), "secondread" if body.use_memory else "stateless", body.stage)


@app.post("/api/cases/{case_id}/triage")
def triage_case(case_id: str, body: StageBody):
    c = get_case(case_id)
    return save_run(c, body.stage, showdown(c, body.stage))


@app.post("/api/triage/custom")
def triage_custom(body: CustomBody):
    writable(body.stage)
    n = read_numbers(body.text)
    amount, usual = body.amount or n["amount"], body.usual_amount or n["usual_amount"]
    case = {"id": f"CU-{uuid.uuid4().hex[:6].upper()}", "customer": "Sandbox customer", "opened": date.today().isoformat(),
            "channel": "Customer message", "message": body.text.strip().replace('"', "'"), "amount": amount, "usual_amount": usual,
            "ratio": round(amount / usual, 1) if amount and usual else n["ratio"], "sector": None, "series": None}
    return save_run(case, body.stage, showdown(case, body.stage))


@app.post("/api/cases/{case_id}/decide")
def decide(case_id: str, body: DecideBody):
    writable(body.stage)
    c = get_case(case_id)
    if decision(case_id, body.stage):
        raise HTTPException(409, "Already decided")
    reason = body.reason.strip() or "Accepted agent proposal."
    learned = write(body.stage, decision_item(c, body.action, reason), body.action)
    with db() as con:
        con.execute("INSERT INTO decisions(case_id,stage,action,reason) VALUES(?,?,?,?)", (case_id, body.stage, body.action, reason))
    return {"ok": True, "new_learning_written": learned}


@app.post("/api/cases/{case_id}/advance")
def advance(case_id: str, body: StageBody, jobs: BackgroundTasks):
    """Time passes: the verified outcome arrives, is retained, and beliefs are rewritten."""
    writable(body.stage)
    c = get_case(case_id)
    d = decision(case_id, body.stage)
    if not d:
        raise HTTPException(409, "Decide first")
    learned = None
    if not d["outcome_seen"]:
        learned = write(body.stage, outcome_item(c, d["action"]), c["truth"]["action"])
        with db() as con:
            con.execute("UPDATE decisions SET outcome_seen=1 WHERE case_id=? AND stage=?", (case_id, body.stage))
        reflecting[body.stage] = "running"
        jobs.add_task(reflect_now, int(body.stage), f"After outcome of {case_id}")
    return {**outcome_view(c, d["action"]), "new_learning_written": learned}


@app.post("/api/feedback/override")
def override(body: OverrideBody, jobs: BackgroundTasks):
    """Disagree & Teach: correction is in memory before this returns; belief rewrite follows in background."""
    with db() as con:
        row = con.execute("SELECT * FROM runs WHERE id=?", (body.run_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Run not found. Ask the agent first.")
    stage, case, result = row["stage"], json.loads(row["case_json"]), json.loads(row["result"])
    writable(stage)
    if case["id"] in CASES and decision(case["id"], stage):
        raise HTTPException(409, "Already decided")
    reason = " ".join(body.reason.split())
    learned = write(stage, correction_item(case, result["secondread"]["action"], body.action, reason), body.action)
    if case["id"] in CASES:
        with db() as con:
            con.execute("INSERT INTO decisions(case_id,stage,action,reason) VALUES(?,?,?,?)", (case["id"], stage, body.action, reason))
    reflecting[stage] = "running"
    jobs.add_task(reflect_now, stage, f"After correction {case['id']}")
    return {"ok": True, "new_learning_written": learned}


@app.get("/api/beliefs")
def all_beliefs():
    return beliefs.history()


@app.post("/api/beliefs/refresh")
def refresh(body: StageBody):
    writable(body.stage)
    with db() as con:
        if not con.execute("SELECT 1 FROM writes WHERE stage=? AND kind!='decision'", (body.stage,)).fetchone():
            raise HTTPException(409, "Nothing new learned yet")
    return beliefs.refresh(body.stage, "Manual refresh", date.today().isoformat())


@app.get("/api/analytics")
def analytics(stage: Stage = Stage(config.LIVE)):
    """KPIs, accuracy series, belief timeline and benchmark. Nothing here is hard-coded."""
    bench = report()
    check = 40 if stage == config.LIVE else int(stage)
    point = lambda arm: next((p for p in bench["arms"][arm]["points"] if p["stage"] == check), None)
    off = next(iter(bench["arms"]["stateless"]["points"]), None)
    with db() as con:
        seen = con.execute("SELECT case_id, action FROM decisions WHERE stage=? AND outcome_seen=1", (stage,)).fetchall()
    session = total((CASES[r["case_id"]], r["action"]) for r in seen)
    history = beliefs.history()
    return {"mode": bench["mode"], "kpis": {"stateless": off, "secondread": off if stage == config.FRESH else point("secondread")},
            "session": session, "benchmark": bench, "team_loss": team_loss(),
            "belief_timeline": [h for h in history if h["stage"] in config.SNAPSHOTS] + [
                h for h in history if h["stage"] == stage and stage in config.WRITABLE and h["label"] != "Live memory"],
            "reflect_status": reflecting.get(int(stage), "idle")}


@app.post("/api/reset")
def reset(body: StageBody):
    """Forgets what this session taught Fresh or Live memory. Seeded history stays."""
    writable(body.stage)
    if reflecting.get(int(body.stage)) == "running":
        raise HTTPException(409, "Beliefs are being rewritten. Try again in a moment.")
    with db() as con:
        docs = [r["doc"] for r in con.execute("SELECT doc FROM writes WHERE stage=?", (body.stage,))]
    if body.stage == config.FRESH:
        memory.clear(body.stage)
    elif docs:
        memory.forget(body.stage, docs)
    with db() as con:
        for table in ("decisions", "writes", "runs"):
            con.execute(f"DELETE FROM {table} WHERE stage=?", (body.stage,))
        con.execute("DELETE FROM beliefs WHERE stage=? AND label!='Live memory'", (body.stage,))
    reflecting.pop(int(body.stage), None)
    return {"ok": True}
