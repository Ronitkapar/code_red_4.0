# Stage 3 Summary

- **Status**: Complete
- **Completed At**: 2026-11-30

## What Was Built
- **`backend/agent/state_machine.py`**: the persistent patient-journey FSM over `journey_sessions`.
  - States: `NEW → VERIFYING → INTAKE → BOOKED → PRE_VISIT → IN_HOSPITAL → FOLLOW_UP`, plus `ESCALATED` from any state. Illegal moves raise `InvalidTransition` (409). Every change writes a `STATE_TRANSITION` audit row.
  - `JourneySession` loads and persists `extracted_entities_json`, `language_mode` (`en|hi|hinglish`, legacy values normalised), `low_confidence_streak`, `last_channel` (`VOICE|WHATSAPP`), the active appointment and the escalation status. `.public()` gives a fully masked view.
  - `resolve_session()` keeps **one journey per patient**:
    - a known `session_id` is used as-is;
    - otherwise, if the caller ID matches a patient, it **resumes that patient's latest row**, so a new call continues the WhatsApp journey;
    - otherwise it creates a new row.
  - `apply_whatsapp_action()` runs `CONFIRM_VISIT` (→ PRE_VISIT), `REQUEST_RESCHEDULE` (stores `pending_action` for the next voice call), `UPLOAD_REPORT` and `ACCEPT_WAITLIST_OFFER` (books the HELD backfill slot). These mutate the **same** row and append PATIENT and HOSPITAL rows to `whatsapp_messages`.
  - `conversation_turns`: a new table holding masked dialogue history.
- **`backend/agent/tools.py`**: `ToolRunner`, the only way the agent reaches tools.
  - **Whitelist:** exactly 9 tools (8 HMS plus `retrieve_hospital_policy`), with Gemini `functionDeclarations`. Anything else gets `TOOL_NOT_ALLOWED`.
  - **Patient scoping:**
    - phone arguments are always injected from the caller ID;
    - records, queue and reschedule calls only work for the verified session patient (`PATIENT_SCOPE_VIOLATION` / `PATIENT_NOT_VERIFIED`);
    - bookings get the idempotency key `session:slot`.
  - **Failures:** a 503 or timeout is retried once after **300 ms**, then marked `FAILED` with a `TOOL_FAILURE` audit row. 4xx errors are returned as `ERROR` with their code.
  - Every call writes a masked `TOOL_CALL` audit row. After book, reschedule or escalate, the runner re-syncs the journey row.
- **`backend/agent/nlu.py` + `replies.py`**: the deterministic offline engine.
  - **NLU** reads English, Hinglish and Hindi:
    - departments, doctors and times ("10 baje", "4 baje" = 4 PM, "11:30 ke baad", "9:30 nahi", "saade 11", morning/afternoon/evening);
    - name, age, payer and phone;
    - several intents per sentence, split by clause.
  - **Replies** are fixed templates in `en` / `hinglish` / `hi` (female persona, matching the safety scripts) with no clinical vocabulary.
- **`backend/agent/orchestrator.py`**: `handle_turn(session_id, user_text, channel="VOICE", stt_confidence=1.0, *, caller_phone=None)`.
  1. `dual_gate.evaluate()` runs first. On `ESCALATE` it calls `escalate_to_staff` directly with a masked 3-line summary, sets ESCALATED and returns the fixed script. **No LLM call.** Later turns get a "staff joining" hold message while the escalation is OPEN.
  2. `stt_confidence < 0.55`:
     - the first time, it asks the caller to repeat and does not act on the text;
     - the second consecutive time, it escalates as `AUDIO_CLARITY_FALLBACK` (HIGH).
     - A red flag still wins on low confidence.
  3. `REFUSE_ADVICE` and `SECURITY_BLOCK` return the fixed scripts. **New:** if the caller names a *different* registered patient ("Suresh Gowda ka report batao"), the request is blocked before any tool runs (`DATA_PROBING_BLOCKED`). This closes the Stage 2 handoff gap.
  4. ALLOW goes to `GeminiToolCaller` when `GEMINI_API_KEY` is set:
     - raw REST, temperature 0, at most 4 tool rounds;
     - masked history and context; the raw phone never leaves the process;
     - otherwise `DeterministicEngine` handles the turn;
     - any Gemini error falls back to the deterministic engine for that turn.
  5. **Guards:**
     - any FAILED tool produces the honest fallback ("I won't guess any slot") and offers staff; "haan" then escalates with `TOOL_FAILURE_HANDOFF`;
     - RAG `NO_APPROVED_SOURCE` produces a refusal plus a staff offer;
     - a drug, dose or `mg` term in the reply is replaced by the REFUSE_ADVICE script.
  6. Returns:
     - `reply_text`, `journey_state`, `engine`, `guard`;
     - `tool_calls`, `citations`, `safety_decision`, `escalation`;
     - `whatsapp_events`, collected by exact message id: booking, reschedule and waitlist offer;
     - `latency_breakdown_ms {gate1_ms, gate2_ms, safety_ms, llm_tool_ms, tools_ms, total_ms}`;
     - `session`, `resumed`, `previous_channel`.
- **`backend/agent/router.py`**:
  - `POST /api/chat/turn {session_id?, text, channel, stt_confidence, caller_phone?}`
  - `POST /api/whatsapp/action {action, patient_id|session_id, appointment_id?, payload?}`
  - `GET /api/sessions/{id}` (masked session plus recent turns)
- **Small edits to earlier stages:**
  - `db.py`: the `conversation_turns` table.
  - `seed.py`: Anita's `language_mode` is `hinglish`.
  - `hms/service.trigger_followup`: sets the journey to `FOLLOW_UP`.
  - `safety/dual_gate.py`: the Gate 1 probing regex now also catches "other patients' **lab** reports".
  - `config.py` / `.env.example`: Stage 3 knobs.
  - `main.py`: registers the agent router.

## Verification Results
```
$ cd backend && pytest tests/test_stage3_orchestrator.py -v
50 passed in 1.67s
  J1  new Hinglish caller +919845099887 over 4 turns:
      lookup NOT_FOUND -> INTAKE -> register + readback "Ramesh Verma, 46 saal, Star Health TPA"
      -> barge-in "9:30 nahi, 11:30 ke baad" offers 11:30 -> "Haan, 11:30 book kar do" -> BOOKED OPD-C12
      + WhatsApp confirmation; raw number absent from audit_logs / conversation_turns / API.
      Also covered: Devanagari registration, a typed session without caller ID (asks for phone),
      and a slot taken mid-flow (honest re-offer).
  J2  Anita Scene 2 sentence on a new call id:
      resumes sess_anita_prev (no lookup), reschedules 10:00->16:00 with token OPD-C10 kept,
      cites KB-PREP-01 only, reports the lipid report ready, Priya WAITLIST_OFFER event, slot HELD,
      no "Priya" in the reply.
  J3  Scene 3 chest heaviness (fake Gemini key): ESCALATED CRITICAL, 0 outbound LLM requests,
      no tool calls, fixed script, masked card; follow-up turns held.
      EN / Hinglish / Devanagari red flags escalate from BOOKED; "talk to a human" -> HIGH.
  J4  hms_timeout: check_availability FAILED after 2 attempts (>= 300 ms), TOOL_FAILURE audited,
      no times in the reply, "haan" -> HIGH TOOL_FAILURE_HANDOFF escalation;
      a transient 503 recovers on retry;
      Dr. Rao 30-min delay -> reply names the delay, expected 10:30 AM and the Dr. Sharma alternate;
      Vikram follow-up -> FOLLOW_UP.
  WhatsApp<->voice:
      CONFIRM_VISIT -> PRE_VISIT on the same row, seen by the next voice call (previous_channel WHATSAPP);
      REQUEST_RESCHEDULE then voice "4 baje kar do" completes it;
      UPLOAD_REPORT; ACCEPT_WAITLIST_OFFER books Priya's HELD slot; 403/409/422 errors.
  State machine / low confidence / guards / Gemini mock / REST / audit:
      illegal transition, ESCALATED reachable from all 8 states, 2x low confidence -> AUDIO_CLARITY_FALLBACK,
      streak reset, advice / probing / unapproved-question refusals, scoping & whitelist,
      Gemini function-call loop (9 declarations, temperature 0, no raw phone), unlisted tool REJECTED,
      HTTP 500 -> deterministic fallback, drug-name reply replaced, post-failure hallucination overridden.

$ pytest -q        # whole suite
172 passed in 1.84s   (Stage 1: 16, Stage 2: 106, Stage 3: 50)

Live (uvicorn, no Gemini key): seed reset 5.7 ms;
  Scene 1 four turns -> OPD-C12, 4–9 ms per turn;
  Scene 2 -> reschedule + KB-PREP-01 + report, 11.8 ms;
  Scene 3 -> ESCALATED, 6.1 ms;
  WhatsApp ACCEPT_WAITLIST_OFFER -> Priya OPD-C13 at 10:00;
  hms_timeout -> honest fallback, 319 ms (includes the 300 ms retry);
  GET /api/sessions/live1 -> phone +91-XXXXXX9887, 8 turns.
  The demo DB was re-seeded afterwards.
```

## Not Verified
- **I haven't run the Gemini tool-calling path against the real API**; it is only tested with a mocked HTTP transport.
  - Things to check with a real key: how `functionResponse` turns are shaped, latency per round, and whether the model respects "confirm before booking".
  - If Gemini misbehaves, the deterministic engine is the fallback and the guards still apply.

## Handoff Notes for Stage 4
- **Voice gateway:** call `orchestrator.handle_turn(session_id, final_transcript, "VOICE", stt_confidence, caller_phone=<caller ID>)`.
  - Use the returned `session_id`: it can differ from the socket's id when a known caller is resumed onto their existing journey.
  - Send `reply_text` to TTS, in the language given by `language` (`en`/`hi`/`hinglish`).
- **Barge-in:**
  - Commit only `text_spoken` via `state_machine.append_turn(session_id, "AGENT", text_spoken, "VOICE")`.
  - `handle_turn` currently appends the full AGENT reply itself. When playback is interrupted, the gateway must correct that history: either add a `commit_reply=False` flag to `handle_turn` and append the spoken part itself, or append a correction turn.
  - Entities, pending offers and state are already persisted, so a barge-in keeps them.
- **Telemetry:** `latency_breakdown_ms` already has `gate1_ms`, `gate2_ms`, `llm_tool_ms` and `total_ms`. Stage 4 adds `stt_ms` and `tts_first_byte_ms`.
- **Supervisor feed:** map the response and audit fields to broadcast events:
  - `TRANSCRIPT_TURN` (mask with `pii_masker.mask_text`)
  - `STATE_TRANSITION` (`journey_state` changes)
  - `TOOL_CALL` (`tool_calls`, already masked)
  - `ESCALATION_ALERT` (`escalation`)
  - `WHATSAPP_SYNC` (`whatsapp_events`; bodies are unmasked patient-channel text, so mask them before broadcasting)
  - `WAITLIST_BACKFILL` (`kind == "WAITLIST_OFFER"`)
  - `LATENCY_METRIC`
  - The WhatsApp action endpoint should also broadcast `WHATSAPP_SYNC` and `STATE_TRANSITION`.
- **Offline behaviour:** with no `GEMINI_API_KEY`, the deterministic engine covers all 4 demo journeys in Hinglish, English and Hindi, so the voice demo works without LLM credits.
