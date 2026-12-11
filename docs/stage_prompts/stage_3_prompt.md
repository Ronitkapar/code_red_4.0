# Stage 3 Prompt — Persistent Patient-Journey State Machine & Tool-Calling Hinglish Orchestrator

## Objective
Build the **Persistent Patient-Journey State Machine** and the **Tool-Calling Receptionist Orchestrator** that connects Dual-Gate Safety, Approved Hospital RAG, all 9 Mock HMS tools, WhatsApp state sync, and failure/fallback recovery.

## Reference Docs to Read
- `docs/MVP_SPEC.md` (Core Demo Journeys 1–4)
- `docs/ARCHITECTURE.md` (State schema & fallback rules)
- `docs/stage_summaries/stage_2_summary.md`

## Exact Deliverables
1. `backend/agent/state_machine.py`:
   - Manages `journey_sessions` in SQLite across states: `NEW`, `VERIFYING`, `INTAKE`, `BOOKED`, `PRE_VISIT`, `IN_HOSPITAL`, `FOLLOW_UP`, `ESCALATED` (reachable from any state).
   - Loads/persists `extracted_entities_json`, `language_mode` (`en` / `hi` / `hinglish`), `low_confidence_streak`, and `last_channel` (`VOICE` / `WHATSAPP`).
   - Exposes `POST /api/whatsapp/action` so 1-tap WhatsApp actions (`CONFIRM_VISIT`, `REQUEST_RESCHEDULE`, `UPLOAD_REPORT`) mutate the exact same `journey_sessions` row and append to `whatsapp_messages`.
2. `backend/agent/orchestrator.py`:
   - `handle_turn(session_id, user_text, channel="VOICE", stt_confidence=1.0)`:
     1. Runs `dual_gate.evaluate(user_text)` first. On `ESCALATE`, immediately calls `escalate_to_staff`, sets state `ESCALATED`, returns fixed non-diagnostic handoff script (zero LLM call).
     2. Tracks `low_confidence_streak` — after 2 consecutive turns with `stt_confidence < 0.55`, auto-escalates with `reason="AUDIO_CLARITY_FALLBACK"`.
     3. Invokes LLM tool-caller (Gemini when `GEMINI_API_KEY` is set + deterministic structured fallback for offline testing) constrained strictly to the 9 Mock HMS tools and `retrieve_hospital_policy`.
     4. Handles Mock HMS 503/timeout with 1 retry (`300 ms`) → honest fallback without hallucinating slots (`TOOL_FAILURE` logged).
     5. Returns `{reply_text, journey_state, tool_calls, citations, safety_decision, whatsapp_events, latency_breakdown_ms}`.
3. `POST /api/chat/turn` REST endpoint for direct text/harness testing.

## Verification Commands
```bash
cd backend && pytest tests/test_stage3_orchestrator.py -v
```
Verify all 4 demo journeys end-to-end via `handle_turn`: new Hinglish registration + booking, returning reschedule + prep RAG + waitlist backfill, urgent Hinglish chest-heaviness escalation, WhatsApp-to-Voice state persistence, and HMS timeout fallback.

## Handoff
Update `docs/progress.md`, `docs/memory.md`, and `docs/stage_summaries/stage_3_summary.md`.
