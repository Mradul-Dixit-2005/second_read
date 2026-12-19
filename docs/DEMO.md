# Demo guide

## Before
1. `python -m app.seed`, then `python -m app.evaluate`. Pill must say **LIVE**.
2. Open **Beliefs and drift**. "After 40 cases" should show rules expired on 3 Nov and 10 Oct. If not: `python -m app.seed --stage 40`.
3. Rehearse every click below. Live wording and verdicts can vary.
4. Press **Reset session** on both Fresh and Live. End on **Fresh**, Triage, Silver Oak 903.

## 60 seconds

| Time | Do | Say |
|---|---|---|
| 0-10s | Point at bill, then **Run both agents** | "Silver Oak's bill is four times normal. Billing teams guess here every day, and learn if they were right weeks later, if ever." |
| 10-25s | **Accept SecondRead**, then **Advance time** | "No experience yet, so both agents send a crew. Seven days later: wrong. Two flats were being charged for each other. We wasted a visit." |
| 25-40s | Orchid Enclave 4D, **Run both agents** | "New customer, different words, in Hinglish. The stateless agent repeats the mistake. SecondRead recalls it and asks for a desk check. Here is the exact memory that decided it." |
| 40-50s | **Beliefs and drift**, then **Benchmark** | "It also knows when a rule dies. These meters were patched on 3 November, so it stopped holding good bills. Same 20 unseen bills: X% without memory, Y% with." |
| 50-60s | **Live, 40+**, **Break my agent**, Teach 1 already run | "Now you teach it. Tell it why it is wrong, and watch the next customer get your rule back. Other agents remember what you decided. SecondRead remembers whether you were right." |

Use X and Y from your live Benchmark tab only.

If the fresh agent gets Silver Oak right first time, do not force it: pick another bill it gets wrong in rehearsal, or use **Disagree & teach**.

## Judge teaching moment (about 40 seconds more)
1. **Teach 1: dialysis centre**, Run, **Disagree & teach**, choose Release.
2. Let the judge type the rule, for example: "Dialysis units flush water all day, so high use is normal."
3. **Teach 2: kidney clinic**, Run. Their rule should appear under "Decided this".

## Hard questions

**Isn't the benchmark built so you win?** Data is built to be hard for keywords, and we say so. All agents share model, prompt, tools and documents. Keyword search is standard BM25. After 20 cases our own agent still follows the outdated rules, and the chart shows it.

**Why not vector search?** Not tested, so we make no claim against it. Our point is the loop: outcomes judged late, beliefs with end dates, corrections that stick.

**Why are "wrong bills blocked" equal with and without memory?** A cautious agent can block every bad bill by holding everything. The cost shows up as delayed cash and wasted visits. Memory removes that cost. (Check this still matches your live numbers.)

**What if someone teaches it nonsense?** A correction stays "Forming" until a verified outcome supports it, and outcomes outrank opinions. Every rule lists its evidence.

**Is it production ready?** No. Next: login, per-team permissions, a connector to the billing system.

## Submission checklist
- [ ] Live benchmark numbers pasted into README
- [ ] Video shows LIVE pill plus `retain`, `recall`, `reflect`
- [ ] Band AI Desktop used on this repo, with screenshot
- [ ] `.env` not committed
- [ ] Official deadline, video length and article rules checked
