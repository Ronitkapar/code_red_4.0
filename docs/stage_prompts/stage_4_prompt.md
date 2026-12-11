# Stage 4 Prompt — Real-Time WebRTC Voice Gateway, Indic STT/TTS & Barge-In Sync

## Objective
Implement the real-time **Voice WebSocket Gateway** (`/ws/voice/{session_id}`) and **Supervisor Live Feed WebSocket** (`/ws/supervisor`), supporting streaming English/Hindi/Hinglish STT/TTS, interruption/barge-in cancellation with playback-offset reconciliation, and per-stage latency telemetry.

## Reference Docs to Read
- `docs/DECISIONS.md` (D-03 Voice Stack)
- `docs/ARCHITECTURE.md` (Voice Gateway & Latency)
- `docs/stage_summaries/stage_3_summary.md`

## Exact Deliverables
1. `backend/voice/providers.py`:
   - `SarvamSTTAdapter` & `SarvamTTSAdapter` (`saarika` / `bulbul`, supporting `en-IN` and `hi-IN` Hinglish) active when `SARVAM_API_KEY` is configured.
   - Graceful `BrowserSpeechFallbackAdapter` (accepts client-side Web Speech API / typed text frames + returns synthesized/browser TTS cue) so the demo never fails even without external API credits.
2. `backend/voice/gateway.py`:
   - WebSocket `/ws/voice/{session_id}` handling:
     - `audio_chunk` / `final_transcript` ingress
     - `barge_in` event: immediately aborts active TTS stream, accepts `{audio_played_ms, text_spoken, text_remaining}`, commits **only `text_spoken`** to session history, and preserves extracted entities.
     - Emits real-time stage latency telemetry: `{stt_ms, gate1_ms, gate2_ms, llm_tool_ms, tts_first_byte_ms, total_e2e_ms}`.
3. WebSocket `/ws/supervisor`:
   - Broadcasts live PII-masked events (`TRANSCRIPT_TURN`, `STATE_TRANSITION`, `TOOL_CALL`, `ESCALATION_ALERT`, `WHATSAPP_SYNC`, `WAITLIST_BACKFILL`, `LATENCY_METRIC`) to all connected Supervisor Console clients.

## Verification Commands
```bash
cd backend && pytest tests/test_stage4_voice_ws.py -v
```
Verify WebSocket turn execution, barge-in truncation (`text_remaining` NOT stored in history), PII-masked supervisor broadcasts, and latency telemetry fields.

## Handoff
Update `docs/progress.md`, `docs/memory.md`, and `docs/stage_summaries/stage_4_summary.md`.
