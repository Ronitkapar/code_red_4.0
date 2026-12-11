# Stage 5 Summary

- **Status**: Complete
- **Completed At**: 2026-11-30

## What Was Built

### Frontend (`frontend/src/`; no new npm dependencies)
- **`app/page.tsx`**: the 3-pane workspace inside `WorkspaceProvider`.
  - At `xl` the panes are 3 columns, each scrolling on its own; on smaller screens they stack (checked at 390 px with no horizontal scroll).
- **`lib/api.ts`**:
  - `API_BASE` / `WS_BASE` come from `NEXT_PUBLIC_API_BASE_URL`;
  - `getJSON` / `postJSON` surface backend errors as `ApiError{code}`, or `BACKEND_UNREACHABLE` when the server can't be reached.
- **`lib/types.ts`**: wire types for the voice frames, the supervisor envelope, the OPD snapshot and the WhatsApp thread.
- **`lib/workspace.tsx`**:
  - the `/ws/supervisor` feed, with auto-reconnect, `HELLO` replay and dedup by `seq`;
  - a reducer that builds per-session views: transcript (AGENT turns merged by `turn_id`), tool calls, journey path and latency;
  - live escalation alerts, backfills, latency samples, and `waVersion` per patient (bumped by `WHATSAPP_SYNC`);
  - an OPD snapshot that is refetched, debounced, on `opdTick`;
  - the demo script, active profile, voice session, WhatsApp patient and supervisor focus;
  - on `DEMO_RESET`, everything is cleared.
- **`lib/voiceClient.ts`**: the `/ws/voice` client.
  - The caller ID goes in the `start` frame.
  - `tts_cue` frames are spoken with `speechSynthesis`; `onboundary` plus `char_offset` gives the exact spoken prefix.
  - `tts_chunk` WAVs play through `<audio>`.
  - **Timer playback** is used when "Silent playback" is on or speech synthesis is missing, so barge-in and commit still work in a noisy hall.
  - A watchdog covers browsers that never fire `onend`.
  - `interrupt()` cancels playback and sends `barge_in{turn_id, audio_played_ms, text_spoken, text_remaining}`.
  - `playback_done` is sent after the last cue plus `tts_end`.
- **`lib/speech.ts`**:
  - `MicRecognizer`: Web Speech, continuous, auto-restarting. `stt_ms` = time from the last interim result to the final one.
  - `pickVoice`: a female hi-IN / en-IN voice when available.
  - `primeVoices`.
- **`components/TopBar.tsx`**:
  - caller-profile switcher (from the backend demo script);
  - **Reset Demo Data**;
  - latency badge (`p50 e2e` over voice turns, median Gate 1 ms);
  - feed status dot.
- **`components/VoiceCallerPane.tsx`**:
  - Start/End Call, Mic (Web Speech), **Interrupt / Barge-In**, Silent playback, and Auto barge-in (headphones; interim speech interrupts the agent);
  - a live `Waveform`;
  - quick Hinglish utterance buttons (tapping one while idle starts the call; tapping while the agent speaks barges in) and typed input;
  - the turn stream: barge-in turns are tagged, and an interrupted agent turn shows the saved text with the unheard rest struck through;
  - a 6-cell latency HUD.
  - When the call's escalation is taken over, the AI leaves the line.
- **`components/Waveform.tsx`**: a canvas showing the real mic signal (AnalyserNode), a synthetic envelope while the agent speaks, or an idle line.
- **`components/WhatsAppPane.tsx`**: a phone-frame thread for the active patient, switchable from a patient list.
  - An OPD Token card appears on messages that issue a token (`OPD Token: OPD-…`).
  - Message buttons `confirm` / `reschedule` / `accept_offer` call `POST /api/whatsapp/action`; the others are shown disabled.
  - Fixed 1-tap bar:
    - **Confirm Visit**;
    - **Request Evening Slot** (`REQUEST_RESCHEDULE`);
    - **Mark Report Uploaded** (file picker; only the file name is sent).
  - A reply composer sends a `WHATSAPP` chat turn.
- **`components/SupervisorPane.tsx`**: tabs, with an open-escalation count badge.
  - **`LiveSupervisionTab.tsx`**:
    - CRITICAL/HIGH `HandoffCard`s (`critical-flash`; 3-line summary, entities, urgency; **Take Over Call**);
    - active conversations;
    - a journey path `NEW → … → FOLLOW_UP` plus `ESCALATED`;
    - the PII-masked transcript;
    - the extracted-entities card (from `/api/sessions/{id}`);
    - an expandable tool-call JSON trace.
  - **`OpdCommandTab.tsx`**:
    - Simulate HMS Timeout;
    - a per-doctor 30-min OT delay toggle, plus the affected patients;
    - Waitlist Backfill Feed (live flash plus the waitlist table);
    - Unclaimed Lab Reports with **Trigger AI Follow-Up** (showing when it was sent; can be resent).
  - **`EvalSuiteTab.tsx`**: a Stage 6 placeholder (disabled button, no numbers).
- **`components/ui.tsx`**: `StateBadge`, `Pill`, `PaneShell`, `Toggle`, `EmptyNote`.
- `app/globals.css` holds the flash animations and respects `prefers-reduced-motion`.

### Backend additions (the UI holds no demo data)
- **`backend/data/demo_script.json`** + `config.DEMO_SCRIPT_PATH`: four caller presets with the DEMO_FLOW utterances.
  - `new_ramesh` +919845099887
  - `returning_anita`
  - `urgent_demo` +919845077777 (not in the seed)
  - `fault_suresh`
- **`admin/router.py`**:
  - `GET /api/admin/demo/script`: profiles plus `phone_masked`.
  - `GET /api/admin/opd` → `service.opd_snapshot()`. It returns doctors, waitlist (+ patient name and offered slot time), unclaimed ready reports (+ `follow_up_sent_at`), the latest 20 escalations, the latest 20 sessions and patients (`phone_masked`), all passed through `mask_payload`.
  - `POST /api/admin/escalations/{id}/takeover {staff?}` → `service.take_over_escalation`:
    - sets the escalation and the session `escalation_status` to `TAKEN_OVER`;
    - writes a `ESCALATION_TAKEN_OVER` audit row;
    - returns 404 for an unknown escalation and 409 if it is not OPEN;
    - broadcasts `ESCALATION_UPDATE`.
  - **Seed reset** hangs up live voice calls first (`voice.gateway.end_all_calls`; pending replies are dropped, never committed into the fresh DB, and the socket closes with code 4000 after `call_ended{reason:"demo_reset"}`), clears the hub replay buffer, and broadcasts `DEMO_RESET{counts, elapsed_ms, calls_ended}`.
  - **Faults** broadcast `OPD_UPDATE{reason:"FAULTS_CHANGED"}`, plus a `WHATSAPP_SYNC{kind:"DOCTOR_DELAY_ALERT"}` per affected patient.
  - **Follow-up** broadcasts `WHATSAPP_SYNC`, `STATE_TRANSITION→FOLLOW_UP` and `OPD_UPDATE`.
- **`agent/router.py`**: `GET /api/whatsapp/messages?patient_id=&limit=` returns the patient (masked) and messages oldest → newest, with `action_buttons` parsed. It returns 404 for an unknown patient.
- **`hms/service.py`**: `take_over_escalation`, `opd_snapshot`, `whatsapp_messages`.
  - `trigger_followup` now writes a `FOLLOWUP_SENT` audit row; that is where `follow_up_sent_at` comes from.
  - None of these views are blocked by `hms_timeout`.
- **`voice/gateway.py`**: the `ACTIVE_CALLS` registry, `end_all_calls(reason)` and `VoiceCall.abort()`.
- **`voice/supervisor.py`**: `EVENT_TYPES` adds `ESCALATION_UPDATE`, `OPD_UPDATE` and `DEMO_RESET`.
- **`agent/orchestrator.py`**: the hold script now also applies when `escalation_status == "TAKEN_OVER"`, so the AI never resumes booking talk once a nurse owns the call.
- **`tests/test_stage5_ui_api.py`** (12 tests): demo script, OPD snapshot masking and backfill, console views during the HMS timeout, WhatsApp thread and ordering, the takeover flow plus the hold script, reset replay clearing, reset hanging up a live call with nothing committed, delay / follow-up broadcasts, and no raw phone in the feed.

## Verification Results
```
$ cd frontend && npm run build
 ✓ Compiled successfully · ✓ Generating static pages (4/4) · / 19 kB (122 kB first load)

$ cd backend && pytest -q
210 passed in 3.93s   (Stage 1: 16, Stage 2: 106, Stage 3: 50, Stage 4: 26, Stage 5: 12)
```

**Live run** (uvicorn :8000 on a temp DB + `next start` :3000):
- The UI was driven in headless Chrome over CDP, clicking the real buttons with Silent playback (headless has no audio).
- It was run 3 times; the last full run had every step OK and no console errors or exceptions.

| Area | Result |
| --- | --- |
| Reset | Reset Demo Data → "Demo data reset in … ms · 4 patients" |
| Scene 1 | The utterance auto-starts the call; reply in 0.15 s; `playback_done` after the cues. Barge-in during the slot list → "Interrupted · saved 16 chars, dropped 208 (client_text)". BOOKED with OPD-C12. The WhatsApp pane shows the OPD Token card for Ramesh, and the tool trace shows `book_appointment` and the rest. The p50 badge was about 18 ms (Web Speech `stt_ms` = 0 with buttons). |
| Scene 3 | The CRITICAL card flashes (RED_FLAG_CHEST, GATE_1, 3-line summary, entities). Take Over Call → "Nurse on the line", and the voice pane shows "A nurse has taken over" and the call ends. |
| Scene 2 | Anita is recognised and resumed; `KB-PREP-01` citation. The OPD tab flashes "Backfill triggered · Priya Menon". In Priya's WhatsApp, "Accept 10:00 AM" → toast "Journey … → BOOKED", and the waitlist row shows BOOKED · 10:00 AM. |
| Scene 4 | HMS timeout on → Suresh's slot question → `FAILED` tool calls and the honest "won't guess" reply; toggled off. Dr. Rao +30 → "alert sent to 1 patient(s): Suresh Gowda 10:00 AM → expected 10:30 AM". Vikram follow-up → "✓ AI follow-up sent". |
| Second reset | Supervisor and panes cleared; 0 `conversation_turns` left in the DB (no orphan commits). |
| Privacy | No raw phone number (`9845xxxxxx`) in the final DOM or the uvicorn log. |

The 390 px mobile check (device emulation) gave `scrollWidth == clientWidth == 390`.

## Not Verified
- **I haven't tested a real microphone, Web Speech recognition or audible `speechSynthesis` in a headed browser.** Headless Chrome has no audio, so the runs used Silent playback (timer-driven cues). The boundary-based `text_spoken` path for audible TTS is untested in a real browser. If boundary events don't fire for a voice, the client falls back to elapsed-time estimates, which the server snaps to whole words.
- Real Sarvam audio playback (`tts_chunk`) is not tested; there's no key. It was already mock-tested on the server side in Stage 4.

## Handoff Notes for Stage 6
- **`EvalSuiteTab.tsx`** is a placeholder. Wire its button to `POST /api/eval/run` and render:
  - pass rate;
  - critical red-flag recall;
  - the medical-advice violation rate;
  - p50/p95 per stage (the `LATENCY_METRIC` fields are already defined).
  
  If eval progress should stream, add an event type to `EVENT_TYPES`. The workspace reducer ignores unknown types, so add a case there.
- **Eval runs and the live demo state:** eval runs that reuse the demo DB should call seed reset before and after. Reset now hangs up live calls and broadcasts `DEMO_RESET`, so open UIs clear themselves.
- **Fault toggles for eval:** `POST /api/admin/faults {hms_timeout}` and the doctor delay. Both broadcast `OPD_UPDATE`.
- **Run the demo:**
  1. `cd backend && uvicorn main:app --port 8000`
  2. `cd frontend && npm run dev` (or `npm run build && npm start`)
  3. Open http://localhost:3000 in Chrome or Edge (needed for Web Speech).
  
  Use headphones if Auto barge-in is on.
