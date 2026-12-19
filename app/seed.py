"""Loads past cases into memory banks and lets Hindsight write its beliefs.

python -m app.seed             all stages
python -m app.seed --stage 20  one stage (0 = fresh, 41 = live)
"""
import argparse

from . import beliefs, config
from .documents import stage_items
from .memory import bank, memory
from .store import backend, db


def seed(stage: int, log=print) -> None:
    items, as_of = stage_items(stage)
    log(f"[{bank(stage)}] loading {len(items)} memories ({config.MEMORY_BACKEND})")
    memory.clear(stage)
    for i in range(0, len(items), 8):
        memory.retain(stage, items[i:i + 8])
        log(f"  {min(i + 8, len(items))}/{len(items)}")
    with db() as con:
        for table in ("decisions", "writes", "runs"):
            con.execute(f"DELETE FROM {table} WHERE stage=?", (stage,))
        con.execute("DELETE FROM beliefs WHERE stage=? AND backend=?", (stage, backend()))
    if items:
        if not memory.wait_until_consolidated(stage):
            log("  WARNING: Hindsight still consolidating. Re-run this stage later for better beliefs.")
        label = "Live memory" if stage == config.LIVE else f"After {stage} cases"
        for r in beliefs.refresh(stage, label, as_of):
            log(f"  {r['status']:<8}{r['confidence']:>3}%  {r['pattern']} -> {r['action']}" + (f" (ended {r['ended_on']})" if r["ended_on"] else ""))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--stage", type=int, choices=config.STAGES)
    a = p.parse_args()
    for s in ([a.stage] if a.stage is not None else config.STAGES):
        seed(s)
    print("Done.")
