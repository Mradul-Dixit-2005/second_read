"""Keyless stand-ins for practising the demo. NOT Hindsight and NOT an LLM.

Memory uses a small hand-written concept list, so its benchmark win here is by construction.
It shows what the mechanism should do. Only a live run can show what Hindsight actually does.
"""
import json
import re

from .documents import as_memory
from .keyword import tokens
from .store import CASES, db

CONCEPTS = {
    "empty_home": ["vacant", "unoccupied", "nil occupancy", "inactive", "taala", "locked", "band pada", "koi rehta", "nobody stays", "dubai", "idle"],
    "running_water": ["seepage", "acoustic", "nocturnal", "overnight", "trench", "damp", "geela", "keechad", "ghoom", "chalti rehti",
                      "water running", "burst", "tap band", "leak"],
    "bad_entry": ["manual entry", "handwritten", "fogged", "photograph", "andaaze", "galat likh", "hurry", "typed"],
    "real_demand": ["banquet", "pool", "intake season", "festive", "curing", "shaadi", "swimming", "wedding"],
    "smart_meter": ["batch-b", "pulse", "endpoint", "telemetry", "digital box", "smart wala", "gadget"],
    "supply_cut": ["intermittent", "compressible", "rotor", "ek ghanta", "kuch der", "do ghante"],
    "medical_water": ["dialysis", "kidney", "ro plant", "r.o.", "haemodialysis"],
    "cooling": ["cooling tower", "chiller", "data centre", "server room"],
}


def concepts(text: str) -> set[str]:
    t = text.lower()
    return {name for name, words in CONCEPTS.items() if any(w in t for w in words)}


def quoted(text: str) -> str:
    m = re.search(r'(?:note|message): "(.*?)"', text, re.S)
    return m.group(1) if m else text


class RehearsalMemory:
    def clear(self, stage):
        with db() as con:
            con.execute("DELETE FROM rehearsal WHERE stage=?", (stage,))

    def retain(self, stage, items):
        with db() as con:
            con.executemany("INSERT OR REPLACE INTO rehearsal VALUES(?,?,?)", [(stage, i["document_id"], json.dumps(i)) for i in items])

    def forget(self, stage, docs):
        with db() as con:
            con.executemany("DELETE FROM rehearsal WHERE stage=? AND doc=?", [(stage, d) for d in docs])

    def wait_until_consolidated(self, stage):
        return True

    def _items(self, stage):
        with db() as con:
            return [json.loads(r["item"]) for r in con.execute("SELECT item FROM rehearsal WHERE stage=?", (stage,))]

    def recall(self, stage, query, limit=8):
        want, words = concepts(query), set(tokens(quoted(query)))
        place = re.search(r"Sector (\d+)\. Meter series ([^.]+)\.", query)
        scored = []
        for i in self._items(stage):
            text, kind = i["content"], i["metadata"]["kind"]
            shared = want & concepts(text)
            overlap = len(words & set(tokens(quoted(text)))) / (len(words) or 1)
            score = 3 * len(shared) + 4 * overlap + (2 if place and place.group(0) in text else 0)
            if score >= 1.5:
                score += {"outcome": 1.0, "correction": 1.0, "decision": 0}[kind]
                scored.append((score, i["timestamp"], i))
        scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
        best = scored[0][0] if scored else 1
        return [as_memory(i, round(s / best, 2)) for s, _, i in scored[:limit]]

    def raw_rules(self, stage):
        """Groups verified outcomes by root cause, then splits a group where the right action changed."""
        groups, rules = {}, []
        items = sorted(self._items(stage), key=lambda i: i["timestamp"])
        done = {i["metadata"]["case_id"] for i in items if i["metadata"]["kind"] == "outcome"}
        for i in items:
            cid, kind = i["metadata"]["case_id"], i["metadata"]["kind"]
            if kind == "outcome":
                groups.setdefault(CASES[cid]["truth"]["family"], []).append((cid, CASES[cid]["truth"]["action"], i))
            elif kind == "correction" and cid not in done:
                action = re.search(r"Correct action: (\w+)", i["content"]).group(1)
                rules.append({"pattern": "Taught: " + i["content"].split("Analyst's rule: ")[1][:90], "action": action, "ended_on": "", "case_ids": [cid],
                              "why": "From a human correction. No verified outcome yet."})
            elif cid not in done and "smart meter" in i["content"].lower():
                groups.setdefault("habit", []).append((cid, "RELEASE", i))
        names = {"batch_b": "Batch-B smart meters, Sector 4, about 8x", "air_line": "Sector 9, intermittent supply, about 4x",
                 "swapped": "Empty home with high usage", "leak": "Usage with everything shut, or damp ground",
                 "genuine": "Known event or extra demand", "misread": "Hand-written reading, no photo",
                 "habit": "New smart meter, very high bill"}
        for name, rows in groups.items():
            parts = []
            for cid, action, i in rows:
                if not parts or parts[-1][0] != action:
                    parts.append((action, []))
                parts[-1][1].append((cid, i))
            for n, (action, ev) in enumerate(parts):
                ended = ""
                if n + 1 < len(parts):
                    d = re.search(r"(\d+) (Oct|Nov) 2026", parts[n + 1][1][0][1]["content"].split("Finding:")[1])
                    ended = f"2026-{ {'Oct': 10, 'Nov': 11}[d.group(2)] }-{int(d.group(1)):02d}" if d else parts[n + 1][1][0][1]["timestamp"][:10]
                finding = ev[-1][1]["content"].split("Finding: ")[-1].split(" Analyst decision")[0] if name != "habit" else "Analysts trust new meters. Not verified."
                rules.append({"pattern": names[name] + (", after fix" if n else ""), "action": action, "ended_on": ended,
                              "case_ids": [c for c, _ in ev], "why": finding})
        return rules


def guess(case: dict) -> tuple[str, str]:
    """Stands in for a sensible LLM with no history."""
    c, ratio = concepts(case["message"]), case.get("ratio") or 5
    if "bad_entry" in c:
        return "HOLD", "Customer says reading was entered wrongly."
    if "real_demand" in c:
        return "RELEASE", "Customer describes real extra usage."
    if c & {"running_water", "empty_home"}:
        return "SITE_VISIT", "Usage with nobody using water suggests a leak."
    return ("HOLD", f"{ratio}x usual is too high to send unchecked.") if ratio >= 3.5 else ("RELEASE", "Increase is within normal variation.")


def decide(case: dict, memories: list[dict], beliefs: list[dict]) -> tuple[str, str, str | None, int]:
    """Same reader for keyword and SecondRead. Only the memory handed to it differs."""
    stale = {cid for b in beliefs if b["status"] == "EXPIRED" for cid in b["case_ids"]}
    votes, first = {}, {}
    for rank, m in enumerate(memories):
        found = re.search(r"Correct action: (\w+)", m["text"])
        if not found or m["case_id"] in stale:
            continue
        a = found.group(1)
        votes[a] = votes.get(a, 0) + (m["relevance"] or 0.5) ** 2
        first.setdefault(a, m)
    if not votes:
        action, why = guess(case)
        return action, why, None, 45
    action = max(votes, key=votes.get)
    m = first[action]
    why = (m["text"].split("Analyst's rule: ")[1] if m["kind"] == "correction" else m["text"].split("Finding: ")[1].split(" Analyst decision")[0])
    return action, f"{m['case_id']}: {why}", m["id"], round(50 + 45 * votes[action] / sum(votes.values()))
