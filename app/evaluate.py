"""Three-way benchmark on 20 unseen cases: stateless, keyword (BM25) and SecondRead.

Same model, prompt, tools and documents for all. Nothing is retained, so test outcomes never reach memory.
Safe to stop and re-run: finished rows are kept. Writes data/benchmark.<mode>.json.

python -m app.evaluate [--fresh]
"""
import argparse
import json
import sys

from . import beliefs, config
from .agent import ARMS, judge
from .memory import bank
from .store import CASES, backend, db, past_cases, total, unseen_cases

LABELS = {"stateless": "Stateless LLM", "keyword": "Keyword RAG (BM25)", "secondread": "SecondRead"}


def eval_stage(stage: int) -> int:
    """Use the live bank (41) for the 40-case checkpoint when it has no session writes
    and captured post-fix EXPIRED beliefs that exp40 missed."""
    if stage != 40 or config.REHEARSAL:
        return stage
    with db() as con:
        dirty = con.execute("SELECT 1 FROM writes WHERE stage=?", (config.LIVE,)).fetchone()
    if dirty:
        return stage
    exp40_expired = {b["ended_on"] for b in beliefs.current(40) if b["status"] == "EXPIRED"}
    live_expired = {b["ended_on"] for b in beliefs.current(config.LIVE) if b["status"] == "EXPIRED"}
    return config.LIVE if live_expired > exp40_expired else stage


def rows():
    with db() as con:
        return [dict(r) for r in con.execute("SELECT * FROM results WHERE backend=?", (backend(),))]


def report() -> dict:
    data, arms = rows(), {}
    for arm in ARMS:
        points = []
        for stage in config.SNAPSHOTS:
            mine = [r for r in data if r["arm"] == arm and r["stage"] == (0 if arm == "stateless" else stage)]
            if not mine:
                continue
            t = total((CASES[r["case_id"]], r["action"]) for r in mine)
            by = {}
            for r in mine:
                truth = CASES[r["case_id"]]["truth"]
                group = "drift" if truth["family"] in ("batch_b", "air_line") else "wording"
                g = by.setdefault(group, {"cases": 0, "correct": 0})
                g["cases"] += 1
                g["correct"] += r["action"] == truth["action"]
            points.append({"stage": stage, **t, "accuracy": round(100 * t["correct"] / t["cases"]), "failed": sum(r["failed"] for r in mine), "groups": by})
        arms[arm] = {"label": LABELS[arm], "points": points}
    return {"mode": "rehearsal" if config.REHEARSAL else "live", "backend": backend(), "test_cases": len(unseen_cases()), "arms": arms,
            "assumptions": {"complaint_cost_inr": config.COMPLAINT_COST, "visit_cost_inr": config.VISIT_COST}}


def team_loss() -> list[dict]:
    """Cumulative avoidable loss from decisions analysts actually made in the 40 past cases."""
    out, running = [], 0
    for n, c in enumerate(past_cases(), 1):
        running += total([(c, c["human_action"])])["loss_inr"]
        out.append({"case": n, "loss_inr": running})
    return out


def path():
    return config.CASES_PATH.parent / f"benchmark.{'rehearsal' if config.REHEARSAL else 'live'}.json"


def main(fresh=False, log=print, save=True, stages=None, arms=None):
    if fresh:
        with db() as con:
            con.execute("DELETE FROM results WHERE backend=?", (backend(),))
    done = {(r["arm"], r["stage"], r["case_id"]) for r in rows() if not r["failed"]}
    want_stages = tuple(stages) if stages else config.SNAPSHOTS
    want_arms = set(arms) if arms else set(ARMS)
    plan = ([("stateless", 0)] if "stateless" in want_arms else []) + [
        (a, s) for s in want_stages for a in ("keyword", "secondread") if a in want_arms
    ]
    sources = {s: eval_stage(s) for s in want_stages}
    if not config.REHEARSAL and sources.get(40) != 40 and 40 in sources:
        log(f"Using {bank(sources[40])} (stage {sources[40]}) for 40-case SecondRead evaluation (has post-fix EXPIRED beliefs).")
    for arm, stage in plan:
        query_stage = sources[stage] if arm == "secondread" and stage in sources else stage
        for c in unseen_cases():
            if (arm, stage, c["id"]) in done:
                continue
            v = judge(c, arm, query_stage, alert=False)
            if v["failed"] and not config.REHEARSAL:
                err = next((s for s in v["steps"] if "rate limit" in s.lower() or "groq" in s.lower()), "; ".join(v["steps"]))
                log(f"ABORTED {arm} {stage} {c['id']}: model call failed ({err}). "
                    f"Not recording fallback HOLD. Re-run `python -m app.evaluate` to resume from saved rows.")
                if save:
                    sys.exit(1)
                return report()
            with db() as con:
                con.execute("INSERT OR REPLACE INTO results VALUES(?,?,?,?,?,?)", (arm, stage, c["id"], v["action"], int(v["failed"]), backend()))
            right = c["truth"]["action"]
            log(f"{arm:<11}{stage:>3}  {c['id']}  {v['action']:<11}{'ok' if v['action'] == right else 'wrong, truth ' + right}")
    r = report()
    if save:
        path().write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    log(f"\n{'':<20}" + "".join(f"{s:>4} cases" for s in config.SNAPSHOTS) + "    wrong releases   cash stuck   loss   (at 40)")
    for a in r["arms"].values():
        if not a["points"]:
            continue
        last = a["points"][-1]
        log(f"{a['label']:<20}" + "".join(f"{p['accuracy']:>9}%" for p in a["points"]) +
            f"    ₹{last['wrong_release_inr']:>10,}   ₹{last['capital_stuck_inr']:>9,}   ₹{last['loss_inr']:,}")
    if config.REHEARSAL:
        log("\nREHEARSAL NUMBERS. Stand-in memory and model. Do not present these as Hindsight results.")
    return r


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--stages", type=int, nargs="+", choices=config.SNAPSHOTS)
    p.add_argument("--arms", nargs="+", choices=ARMS)
    a = p.parse_args()
    main(a.fresh, stages=a.stages, arms=a.arms)
