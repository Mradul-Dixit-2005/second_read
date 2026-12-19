# SecondRead

**Other agents remember what you decided. SecondRead remembers whether you were right.**

**Problem.** Utility billing teams hold suspicious bills and guess: send it, hold it, or send a crew? The real answer arrives 7 to 18 days later as a complaint, a refund or a wasted visit. By then nobody links it back to the decision, so the same mistake repeats.

**Solution.** SecondRead stores every decision, then stores how it turned out. It recalls that experience for the next customer, even when they describe the fault in Hinglish and the old case was an engineer's note. When a real-world fix makes a rule obsolete, it retires the rule.

Built with Hindsight (memory), Groq `openai/gpt-oss-120b` (tool calling), FastAPI. All companies, people and bills are synthetic.

## How it works

```mermaid
flowchart LR
  B[Suspicious bill] --> R[Hindsight recall]
  R --> A[Groq agent]
  P[Beliefs] --> A
  A -->|tool call| V{Validator}
  V -->|rejected: error sent back| A
  V --> T1[release_bill_with_audit_log]
  V --> T2[escalate_revenue_risk]
  V --> T3[hold_and_dispatch_field_tech]
  V --> T4[draft_customer_alert]
  T1 & T2 & T3 & T4 --> H[Human accepts or teaches]
  H -->|retain decision or correction| M[(Hindsight)]
  O[Outcome, 7-18 days later] -->|retain right or wrong| M
  M -->|reflect| P
  M --> R
```

| Hindsight call | When | Why it matters | Code |
|---|---|---|---|
| `retain` | Decision, correction, outcome | Three separate documents, so the mistake stays visible next to the truth | `app/documents.py` |
| `recall` | Every bill, before the model runs | Links cases by cause, not wording | `app/memory.py` |
| `reflect` | After each outcome or correction | Rewrites rules and gives end dates to expired ones | `app/beliefs.py` |

Confidence is calculated in code from verified outcomes: `(for + 1) / (total + 2)`. The model never invents it.

## Quickstart (Python 3.11+)

Windows PowerShell:
```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --port 8000
```
macOS / Linux:
```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --port 8000
```
Open http://localhost:8000. Without keys it starts in **LOCAL REHEARSAL MODE** and fills itself with practice data.

### Go live
Add `HINDSIGHT_API_KEY` and `GROQ_API_KEY` to `.env`, stop the server, then:
```
python -m app.seed
python -m app.evaluate
uvicorn app.main:app --port 8000
```
`app.evaluate` makes at least 140 model calls. If Groq rate-limits you, run it again: finished rows are kept.

## Benchmark

20 unseen bills, three agents, same model, prompt, tools and documents. Only memory differs.

| Agent | After 5 cases | After 20 | After 40 | Wrongly billed (₹) | Cash delayed (₹) | Loss (₹) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Stateless LLM | 60% | 60% | 60% | ₹0 | ₹2,61,280 | ₹2,400 |
| Keyword RAG (BM25) | 75% | 65% | 80% | ₹0 | ₹82,224 | ₹1,200 |
| **SecondRead (Hindsight)** | **70%** | **55%** | **85%** | **₹0** | **₹82,224** | **₹0** |

*Measured live using Hindsight Cloud + Groq (`data/benchmark.live.json`). At 20 cases, SecondRead temporarily dips to 55% while still applying the pre-3 Nov defect rule; by 40 cases, Hindsight expires the outdated belief and accuracy recovers to **85% with ₹0 loss**.*

Two things are tested:
- **New words, same cause.** Unseen messages share no content words with past notes and findings of the same fault. Enforced by a test.
- **Rules that expire.** Sector 4 meters were faulty until a 3 Nov patch. Sector 9 readings were inflated by air until valves were fitted on 10 Oct.

## Reliability
- The decisive tool call is the verdict, so text and action cannot disagree.
- Malformed tool calls are repaired from Groq's `failed_generation`, then retried as plain JSON, then replaced by a marked safe hold.
- Cited memories must really have been recalled. Amounts come from the ledger, not the model.
- If a live service fails, the app says so. It never switches quietly to rehearsal.

## Limits
- Synthetic data with planted patterns: this shows the mechanism, not field accuracy.
- Keyword baseline is BM25. Dense-embedding RAG was not tested.
- Tools write local drafts only. Nothing is sent to a customer or crew.
- No login. Keep it local, or add access control before hosting: visitors could spend your API credits and teach it bad rules.

## Tests
`python -m pytest -q` (no keys needed)
