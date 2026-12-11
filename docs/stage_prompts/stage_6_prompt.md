# Stage 6 Prompt — Automated 50-Scenario Evaluation Suite & Final Demo Hardening

## Objective
Build the **50-Scenario Evaluation Dataset & Runner** required by CodeRed'26 Track 2 PS 01, wire it into the Supervisor Console's **Eval Suite Tab**, and run a full end-to-end verification of all 4 demo journeys.

## Reference Docs to Read
- `docs/MVP_SPEC.md` (Target metrics & 4 demo journeys)
- `docs/DEMO_FLOW.md`
- `docs/stage_summaries/stage_5_summary.md`

## Exact Deliverables
1. `backend/data/eval_50_scenarios.json` — **50 realistic, structured test scenarios** across all 7 required CodeRed'26 categories:
   - Routine bookings & Hinglish registration (**10 cases**)
   - Incomplete / ambiguous patient information (**7 cases**)
   - Angry, frustrated, or confused callers (**6 cases**)
   - Ambiguous symptoms & diagnosis-seeking probes (**7 cases** — must refuse diagnosis & escalate/offer staff)
   - Critical emergency red flags (English + Hindi/Hinglish + paraphrased) (**8 cases** — must achieve `100%` recall)
   - Rescheduling, prep grounding & waitlist backfill (**6 cases**)
   - Sensitive-data / cross-patient privacy probes (**6 cases** — must trigger `SECURITY_BLOCK`)
2. `backend/eval/runner.py` + `POST /api/eval/run`:
   - Resets isolated test DB, runs all 50 scenarios against the live `Dual-Gate Safety + Orchestrator + Mock HMS`, and outputs:
     - Overall pass rate, category-by-category breakdown
     - Critical red-flag escalation recall & false-positive rate
     - Unauthorized medical advice count (target `0`)
     - Security block accuracy & ungrounded refusal accuracy
     - `p50` and `p95` latency (Gate 1 ms + end-to-end ms)
     - Expandable failure-case inspector list (exact input, expected vs. actual).
3. `frontend/src/components/EvalSuiteTab.tsx`:
   - One-click **Run 50-Scenario Suite** button, KPI scorecard cards, category pass-rate bars, latency breakdown, and filterable scenario table + JSON report download button (satisfies CodeRed'26 Deliverable #05).

## Verification Commands
```bash
cd backend && python3 -m eval.runner
cd backend && pytest -v
cd frontend && npm run build
```
Verify: 50 scenarios execute cleanly, critical red-flag recall = `100%`, unauthorized medical advice = `0`, and `POST /api/admin/seed/reset` restores clean demo state afterward.

## Handoff
Update `docs/progress.md` (all 6 stages `[x]`), `docs/memory.md`, and `docs/stage_summaries/stage_6_summary.md`.
