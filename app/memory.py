"""Hindsight memory layer: retain, recall, reflect. One bank per experience stage.

Decision, outcome and correction are separate documents, so nothing erases what the team once believed.
"""
import asyncio
import time

from hindsight_client import Hindsight

from . import config
from .rehearsal import RehearsalMemory

MISSION = ("Help water billing analysts judge suspicious bills. Messages mix English, Hindi and technical notes: link cases by "
           "underlying cause, not wording. Verified outcomes outrank analyst decisions. Track when a lesson stops applying after a fix.")


def bank(stage: int) -> str:
    return f"{config.BANK_PREFIX}-" + {config.FRESH: "fresh", config.LIVE: "live"}.get(stage, f"exp{stage}")


class HindsightMemory:
    """Opens a fresh client per call: safe across FastAPI worker threads."""

    def _run(self, work):
        async def go():
            client = Hindsight(base_url=config.HINDSIGHT_BASE_URL, api_key=config.HINDSIGHT_API_KEY, timeout=180.0)
            try:
                return await work(client)
            finally:
                await client.aclose()
        return asyncio.run(go())

    @staticmethod
    async def _ignore_missing(call):
        try:
            await call
        except Exception as e:
            if getattr(e, "status", None) != 404:
                raise

    def clear(self, stage):
        async def work(c):
            await self._ignore_missing(c.adelete_bank(bank(stage)))
            await c.acreate_bank(bank_id=bank(stage), name=f"SecondRead {bank(stage)}", mission=MISSION, disposition_skepticism=4)
        self._run(work)

    def retain(self, stage, items):
        self._run(lambda c: c.aretain_batch(bank_id=bank(stage), items=items))

    def forget(self, stage, docs):
        async def work(c):
            for d in docs:
                await self._ignore_missing(c.documents.delete_document(bank(stage), d))
        self._run(work)

    def wait_until_consolidated(self, stage, limit=900):
        async def stats(c):
            return await c.banks.get_agent_stats(bank(stage), refresh=True)
        end = time.time() + limit
        while time.time() < end:
            s = self._run(stats)
            if not (s.pending_consolidation or 0) and not (s.pending_operations or 0):
                return True
            time.sleep(5)
        return False

    def recall(self, stage, query, limit=8):
        def fetch(c, tagged: bool):
            kw = dict(bank_id=bank(stage), query=query, budget="mid", max_tokens=3000,
                      types=["world", "experience"], include_chunks=True, max_chunk_tokens=4000)
            if tagged:
                kw.update(tags=["kind:outcome", "kind:correction"], tags_match="any")
            return c.arecall(**kw)

        async def work(c):
            r = await fetch(c, tagged=True)
            if not (r.results or []):
                r = await fetch(c, tagged=False)
            return r

        r = self._run(work)
        chunks = getattr(r, "chunks", None) or {}
        out, seen = [], set()
        for m in r.results or []:
            meta, doc = m.metadata or {}, m.document_id or ""
            case_id = meta.get("case_id") or doc.split(":")[0] or None
            kind = meta.get("kind") or (doc.split(":")[1] if ":" in doc else None)
            dedup = (case_id, kind) if case_id else m.text
            if dedup in seen:
                continue
            seen.add(dedup)
            chunk = chunks.get(m.chunk_id) if getattr(m, "chunk_id", None) else None
            text = (getattr(chunk, "text", None) or m.text) if chunk else m.text
            when = m.occurred_start or m.mentioned_at
            out.append({"text": text, "type": m.type or "memory", "case_id": case_id,
                        "kind": kind,
                        "date": str(when)[:10] if when else None,
                        "relevance": round(min(m.scores.final, 1), 2) if m.scores and m.scores.final is not None else None})
            if len(out) >= limit:
                break
        return out

    def raw_rules(self, stage):
        from .beliefs import QUERY, SCHEMA
        r = self._run(lambda c: c.areflect(bank_id=bank(stage), query=QUERY, budget="mid", response_schema=SCHEMA))
        rules = (r.structured_output or {}).get("rules")
        if not rules:
            raise RuntimeError(f"Hindsight reflect returned no structured rules: {r.structured_output_error or 'empty'}")
        return rules


memory = RehearsalMemory() if config.MEMORY_BACKEND == "rehearsal" else HindsightMemory()
