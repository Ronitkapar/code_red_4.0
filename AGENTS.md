# AGENTS.md — ArogyaDesk AI (CodeRed'26 Track 2 PS 01)

You are an autonomous CLI coding agent (`agy`) implementing **ArogyaDesk AI**, a voice-first English/Hindi/Hinglish autonomous hospital receptionist for **CodeRed'26 Track 2, Problem Statement 01 (Cassette Labs)**.

## Trigger Command Protocol
When the user says:
`start implementing stage N` (for `N` in `1..6`):
1. **Read ONLY what you need** to avoid context bloat:
   - `docs/progress.md` (confirm prior stage is `[x]` Complete)
   - `docs/memory.md` (current file paths, ports, env vars, gotchas)
   - `docs/DECISIONS.md` (locked architectural choices)
   - `docs/stage_prompts/stage_N_prompt.md` (your exact scope and acceptance criteria)
   - Previous stage summary (`docs/stage_summaries/stage_{N-1}_summary.md`) if `N > 1`
   - Reference `docs/ARCHITECTURE.md`, `docs/MVP_SPEC.md`, `docs/SEED_DATA.md`, or `docs/DEMO_FLOW.md` **only** for the sections cited in `stage_N_prompt.md`.
2. **Stay strictly within Stage N scope.** Do not implement future stages or refactor unrelated modules.
3. **Run verification commands** listed at the bottom of `stage_N_prompt.md` before finishing.
4. **Update tracking files** before ending your turn:
   - Mark Stage N complete in `docs/progress.md`.
   - Record concrete file paths, commands, ports, and discovered gotchas in `docs/memory.md`.
   - Fill `docs/stage_summaries/stage_N_summary.md` with what was built, verified outputs, and handoff notes for Stage `N+1`.

## Non-Negotiable Engineering & Safety Guardrails
- **Zero Diagnosis / Zero Medical Advice**: The receptionist is strictly a hospital operations assistant. Never generate diagnoses, symptom severity scores, or medication advice.
- **Deterministic vs. AI Boundary**:
  - **100% Deterministic**: Gate 1 red-flag/distress/human-transfer circuit breaker (`<15 ms`), atomic slot locking, waitlist backfill, DPDP PII masking, and immutable audit logging.
  - **AI-Driven**: Hinglish NLU/response (constrained strictly to approved hospital RAG + tool outputs) and Gate 2 semantic urgency classifier (`temperature=0.0`).
  - **Human-Owned**: Clinical decisions, triage grading, and escalated warm-handoff calls.
- **Seeded Demo Determinism**: Never hardcode mock data inside UI components. All demo entities live in SQLite via `backend/seed.py` and must be resettable via `POST /api/admin/seed/reset`.
- **No Unverified Hallucinations**: On HMS tool timeout/error (including fault-injection toggle) or missing RAG match, refuse cleanly and offer human handoff.
