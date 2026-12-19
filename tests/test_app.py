"""Run: python -m pytest -q   (no keys or network needed)"""
import os
import tempfile

os.environ.update(MEMORY_BACKEND="rehearsal", LLM_BACKEND="rehearsal", DB_PATH=os.path.join(tempfile.mkdtemp(), "t.db"))

import json
import re
from types import SimpleNamespace as NS

import groq
import httpx
import pytest
from fastapi.testclient import TestClient

from app import agent, beliefs, config, evaluate, keyword
from app.documents import stage_items
from app.main import app
from app.memory import HindsightMemory
from app.store import CASES, past_cases, unseen_cases
from app.tools import ToolError, extract_calls, validate

LIVE, FRESH = config.LIVE, config.FRESH
CASE = CASES["HB-2001"]
MEM = [{"text": "past", "type": "experience", "kind": "outcome", "case_id": "HB-1006", "date": "2026-08-04", "relevance": 0.9}]
HOLD = {"bill_id": "HB-2001", "amount_inr": 5, "anomaly_type": "tags swapped", "reason": "r", "confidence": 88, "recalled_precedent": "M1"}
ALERT = {"bill_id": "HB-2001", "channel": "sms", "message_body": "We paused your bill."}


@pytest.fixture(scope="module")
def web():
    with TestClient(app) as c:
        yield c


def reply(*calls, content=None):
    return NS(content=content, tool_calls=[NS(id=f"c{i}", function=NS(name=n, arguments=a if isinstance(a, str) else json.dumps(a)))
                                           for i, (n, a) in enumerate(calls)] or None)


def bad_request(broken=""):
    return groq.BadRequestError("tool_use_failed", response=httpx.Response(400, request=httpx.Request("POST", "http://x")),
                                body={"error": {"code": "tool_use_failed", "failed_generation": broken}})


@pytest.fixture
def fake_groq(monkeypatch):
    def install(replies):
        seen = []

        def call(messages, **kw):
            seen.append((list(messages), kw))
            r = replies.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        monkeypatch.setattr(config, "LLM_BACKEND", "groq")
        monkeypatch.setattr(agent, "call", call)
        monkeypatch.setattr(agent.memory, "recall", lambda *a, **k: [dict(m) for m in MEM])
        return seen
    return install


# ---------- dataset and benchmark integrity ----------
def test_unseen_messages_share_no_content_words_with_past_cases():
    stop = keyword.STOP | {"meter", "bill", "water"}
    words = lambda s: set(re.findall(r"[a-z0-9]+", s.lower())) - stop
    for c in unseen_cases():
        past = [p for p in past_cases() if p["truth"]["family"] == c["truth"]["family"]]
        assert past and not any(words(c["message"]) & words(p["message"] + " " + p["truth"]["text"]) for p in past), c["id"]


def test_no_future_outcomes_in_any_stage():
    for stage in config.SNAPSHOTS:
        items, as_of = stage_items(stage)
        assert items and all(i["timestamp"][:10] <= as_of for i in items)
        assert not any("HB-2" in i["content"] for i in items)
    assert max(i["timestamp"][:10] for i in stage_items(40)[0]) < min(c["opened"] for c in unseen_cases())
    assert all(7 <= c["truth"]["days_later"] <= 18 for c in CASES.values())


def test_three_way_benchmark(web):
    arms = evaluate.report()["arms"]
    at = lambda arm, stage: next(p for p in arms[arm]["points"] if p["stage"] == stage)
    assert all(p["cases"] == 20 for a in arms.values() for p in a["points"])
    assert at("secondread", 40)["accuracy"] >= at("keyword", 40)["accuracy"] + 20
    assert at("secondread", 40)["accuracy"] > at("secondread", 20)["accuracy"]
    assert at("secondread", 20)["groups"]["drift"]["correct"] == 0  # stale rule hurts before the fix is learned
    assert at("secondread", 40)["loss_inr"] < at("keyword", 40)["loss_inr"]


def test_benchmark_arms_get_same_prompt_and_tools(fake_groq):
    seen = fake_groq([reply(("escalate_revenue_risk", {**HOLD, "recalled_precedent": "none"})) for _ in range(3)])
    for arm in agent.ARMS:
        agent.judge(CASE, arm, 40, alert=False)
    assert len({m[0]["content"] for m, _ in seen}) == 1 and len({json.dumps(k) for _, k in seen}) == 1
    assert "MEMORIES\nnone" in seen[0][0][1]["content"] and "MEMORIES\nnone" not in seen[1][0][1]["content"]


def test_beliefs_expire_after_fix_and_confidence_is_computed(web):
    rules = beliefs.current(40)
    old = [r for r in rules if r["status"] == "EXPIRED"]
    assert {r["ended_on"] for r in old} == {"2026-11-03", "2026-10-10"}
    r = beliefs.grade([{"pattern": "p", "action": "HOLD", "ended_on": "soon", "case_ids": ["HB-1001", "HB-9999"], "why": "w"}], 40)[0]
    assert r["case_ids"] == ["HB-1001"] and r["confidence"] == 67 and r["status"] == "FORMING" and r["ended_on"] is None


# ---------- tool calls ----------
@pytest.mark.parametrize("text", [
    '```json\n{"name": "draft_customer_alert", "arguments": %s}\n```' % json.dumps(ALERT),
    '<function=draft_customer_alert>%s</function>' % json.dumps(ALERT),
    'Sure! {"name":"draft_customer_alert","arguments":%s} Done.' % json.dumps(json.dumps(ALERT)),
    '{"tool_calls":[{"function":{"name":"draft_customer_alert","arguments":%s}}]}' % json.dumps(ALERT),
    '{"name":"draft_customer_alert","arguments":{"bill_id":"HB-2001","channel":"sms","message_body":"We paused your bill.",},}',
])
def test_parser_rescues_malformed_calls(text):
    assert extract_calls(text) == [("draft_customer_alert", ALERT)]


@pytest.mark.parametrize("text", ["", "no json", "{broken", '{"name":"rm_rf","arguments":{}}', "[[[{", '{"name":"draft_customer_alert","arguments":"{x"}'])
def test_parser_ignores_garbage(text):
    assert extract_calls(text) == []


def test_validation():
    assert validate("escalate_revenue_risk", HOLD, CASE, {"M1"})["amount_inr"] == CASE["amount"]  # model cannot invent money
    for bad in ({**HOLD, "bill_id": "HB-1"}, {**HOLD, "recalled_precedent": "M9"}, {**HOLD, "confidence": 400}, {**HOLD, "confidence": "high"}, None):
        with pytest.raises(ToolError):
            validate("escalate_revenue_risk", bad, CASE, {"M1"})


def test_two_step_tool_flow(fake_groq):
    seen = fake_groq([reply(("escalate_revenue_risk", HOLD)), reply(("draft_customer_alert", ALERT))])
    v = agent.judge(CASE, "secondread", LIVE)
    assert v["action"] == "HOLD" and [c["name"] for c in v["tool_calls"]] == ["escalate_revenue_risk", "draft_customer_alert"]
    assert v["memory_trace"]["precedent"]["case_id"] == "HB-1006" and seen[1][0][-1]["role"] == "tool"


def test_invented_citation_is_sent_back_and_retried(fake_groq):
    fake_groq([reply(("escalate_revenue_risk", {**HOLD, "recalled_precedent": "M9"})), reply(("escalate_revenue_risk", HOLD))])
    v = agent.judge(CASE, "secondread", LIVE, alert=False)
    assert v["action"] == "HOLD" and not v["failed"] and any("M9" in s for s in v["steps"])


@pytest.mark.parametrize("replies", [
    [bad_request('<function=escalate_revenue_risk>%s</function>' % json.dumps(HOLD))],
    [bad_request("nothing useful"), reply(content=json.dumps({"name": "escalate_revenue_risk", "arguments": HOLD}))],
    [reply(("escalate_revenue_risk", "{broken")), reply(("escalate_revenue_risk", HOLD))],
    [reply(("delete_all", {})), reply(("escalate_revenue_risk", HOLD))],
    [reply(content="I think we should hold"), reply(("escalate_revenue_risk", HOLD))],
])
def test_bad_tool_calls_recover(fake_groq, replies):
    fake_groq(replies)
    v = agent.judge(CASE, "secondread", LIVE, alert=False)
    assert v["action"] == "HOLD" and v["confidence"] == 88 and not v["failed"]


@pytest.mark.parametrize("replies", [
    [reply(content="nonsense") for _ in range(4)],
    [groq.APIConnectionError(request=httpx.Request("POST", "http://x"))],
    [bad_request(), bad_request(), bad_request(), bad_request(), bad_request(), bad_request(), bad_request(), bad_request()],
])
def test_model_failure_is_safe_and_marked(fake_groq, replies):
    fake_groq(replies)
    v = agent.judge(CASE, "secondread", LIVE)
    assert v["failed"] and v["action"] == "HOLD" and v["confidence"] == 0


def test_memory_off_never_recalls(fake_groq, monkeypatch):
    fake_groq([reply(("escalate_revenue_risk", {**HOLD, "recalled_precedent": "none"}))])
    monkeypatch.setattr(agent.memory, "recall", lambda *a, **k: pytest.fail("recalled"))
    assert agent.judge(CASE, "stateless", LIVE, alert=False)["memory_trace"]["recalled_memories"] == []


# ---------- API ----------
def test_api_hides_truth_until_outcome(web):
    for stage in config.STAGES:
        r = web.get(f"/api/state?stage={stage}")
        assert r.status_code == 200 and len(r.json()["cases"]) == 20 and "truth" not in r.text
    assert "truth" not in web.post("/api/cases/HB-2001/triage", json={"stage": LIVE}).text
    assert web.get("/api/state?stage=7").status_code == 422
    assert web.get("/api/evidence/HB-2001").status_code == 404


def test_learns_from_wrong_decision(web):
    web.post("/api/reset", json={"stage": FRESH})
    first = web.post("/api/cases/HB-2001/triage", json={"stage": FRESH}).json()["secondread"]
    assert first["memory_trace"]["recalled_memories"] == [] and first["action"] == "SITE_VISIT"
    assert web.post("/api/cases/HB-2001/advance", json={"stage": FRESH}).status_code == 409
    web.post("/api/cases/HB-2001/decide", json={"stage": FRESH, "action": "SITE_VISIT"})
    assert web.post("/api/cases/HB-2001/decide", json={"stage": FRESH, "action": "HOLD"}).status_code == 409
    out = web.post("/api/cases/HB-2001/advance", json={"stage": FRESH}).json()
    assert out["was_right"] is False and out["new_learning_written"]["kind"] == "outcome"
    second = web.post("/api/cases/HB-2002/judge", json={"stage": FRESH}).json()
    assert second["action"] == "HOLD" and second["memory_trace"]["precedent"]["case_id"] == "HB-2001"
    web.post("/api/reset", json={"stage": FRESH})
    assert web.post("/api/cases/HB-2002/judge", json={"stage": FRESH}).json()["action"] == "SITE_VISIT"


def test_snapshots_are_read_only(web):
    for stage in config.SNAPSHOTS:
        assert web.post("/api/cases/HB-2001/decide", json={"stage": stage, "action": "HOLD"}).status_code == 409
        assert web.post("/api/triage/custom", json={"text": "bill is too high", "stage": stage}).status_code == 409


def test_disagree_and_teach_carries_to_next_case(web):
    ask = lambda text, amount, usual: web.post("/api/triage/custom", json={"text": text, "amount": amount, "usual_amount": usual}).json()
    a = ask("We run a dialysis centre. Nothing is leaking, machines run all day.", 96000, 21000)
    assert a["secondread"]["action"] != "RELEASE"
    r = web.post("/api/feedback/override", json={"run_id": a["run_id"], "action": "RELEASE", "reason": "Dialysis units flush water all day, high use is normal"})
    assert r.json()["new_learning_written"]["kind"] == "correction"
    b = ask("Kidney care clinic se bol raha hoon, do naye bed lagaye", 74500, 16000)
    assert b["secondread"]["action"] == "RELEASE" and "Dialysis units flush" in b["secondread"]["reason"]
    assert b["stateless"]["action"] != "RELEASE"
    timeline = web.get(f"/api/analytics?stage={LIVE}").json()["belief_timeline"]
    assert any(a["case"]["id"] in r["case_ids"] and r["status"] == "FORMING" for r in timeline[-1]["rules"])
    web.post("/api/reset", json={"stage": LIVE})
    assert ask("Kidney care clinic, do naye bed", 74500, 16000)["secondread"]["action"] != "RELEASE"


def test_custom_reads_numbers_and_rejects_bad_input(web):
    c = web.post("/api/triage/custom", json={"text": "Is baar Rs 48,200 aa gaya, pehle 5,100 aata tha"}).json()["case"]
    assert (c["amount"], c["usual_amount"], c["ratio"]) == (48200, 5100, 9.5)
    assert web.post("/api/triage/custom", json={"text": "hi"}).status_code == 422
    assert web.post("/api/triage/custom", json={"text": "long enough", "amount": -5}).status_code == 422
    assert web.post("/api/feedback/override", json={"run_id": "nope", "action": "HOLD", "reason": "because"}).status_code == 404


def test_analytics(web):
    a = web.get(f"/api/analytics?stage={LIVE}").json()
    assert a["mode"] == "rehearsal" and a["kpis"]["secondread"]["stage"] == 40 and len(a["team_loss"]) == 40
    assert [b["stage"] for b in a["belief_timeline"]][:3] == list(config.SNAPSHOTS)


def test_ui_assets_are_local(web):
    page = web.get("/").text
    for src in re.findall(r'(?:script src|stylesheet" href)="([^"]+)"', page):
        assert src.startswith("/static/") and web.get(src).status_code == 200


def test_hindsight_calls_match_installed_sdk(monkeypatch):
    """Sends real SDK requests to a local fake server: proves arguments and paths are accepted by the SDK."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    hits = []

    class H(BaseHTTPRequestHandler):
        def handle_any(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            hits.append((self.command, self.path, json.loads(body) if body else None))
            if self.path.endswith("/recall"):
                out = {"results": [{"id": "1", "text": "x", "type": "experience", "document_id": "HB-1001:outcome",
                                    "occurred_start": "2026-07-29T09:00:00Z", "scores": {"final": 1.2, "reranker": 0.5, "semantic": 0.5, "keyword": 0.1}}]}
            elif self.path.endswith("/reflect"):
                out = {"text": "t", "structured_output": {"rules": [{"pattern": "p", "action": "RELEASE", "why": "w", "case_ids": [], "ended_on": ""}]}}
            elif "/documents/" in self.path:
                out = {"success": True, "message": "m", "document_id": "d", "memory_units_deleted": 1}
            else:
                out = {"success": True, "bank_id": "b", "items_count": 1, "async": False, "name": "n", "mission": "m",
                       "disposition": {"skepticism": 4, "literalism": 3, "empathy": 3}}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_any

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(config, "HINDSIGHT_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
    m = HindsightMemory()
    m.clear(5)
    m.retain(5, stage_items(5)[0])
    assert m.recall(5, "q")[0] == {"text": "x", "type": "experience", "case_id": "HB-1001", "kind": "outcome", "date": "2026-07-29", "relevance": 1}
    assert m.raw_rules(5)[0]["action"] == "RELEASE"
    m.forget(5, ["CU-1:correction"])
    assert any(method == "DELETE" and "documents" in path for method, path, _ in hits)
    sent = next(b for _, _, b in hits if b and "items" in b)
    assert sent["items"][0]["document_id"] == "HB-1001:decision" and sent["items"][0]["timestamp"].startswith("2026-07-06")
    srv.shutdown()
