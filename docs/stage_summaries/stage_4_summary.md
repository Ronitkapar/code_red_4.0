# Stage 4 Summary

- **Status**: Complete
- **Completed At**: 2026-11-30

## What Was Built
- **`backend/voice/providers.py`**: the speech providers.
  - **Sarvam STT, `SarvamSTTAdapter`:**
    - `saarika:v2.5`, raw REST (`POST /speech-to-text`, multipart, header `api-subscription-key`).
    - Sarvam returns no confidence score, so a transcript gets 0.9 and an empty one gets 0.0. Empty audio therefore triggers Stage 3's ask-to-repeat or low-confidence path.
  - **Sarvam TTS, `SarvamTTSAdapter`:**
    - `bulbul:v2`, speaker `anushka` (female, matching the persona).
    - It makes one request per sentence and runs as an async generator, so sentence 1 plays while the rest is still being synthesised.
    - Duration comes from the WAV header.
  - **Browser fallback, `BrowserSpeechFallbackAdapter`:**
    - STT is client-side Web Speech (or typed text) sent as `final_transcript`.
    - TTS returns per-sentence `tts_cue`s (`lang` `hi-IN`/`en-IN`, voice hint `female`) with estimated durations.
  - **Selection:**
    - Sarvam when `SARVAM_API_KEY` is set (read per call); `en→en-IN`, `hi|hinglish→hi-IN`.
    - Any Sarvam error raises `ProviderUnavailable`. The gateway then falls back to the browser for that turn, so the call never drops.
- **`backend/voice/gateway.py`**: `/ws/voice/{session_id}`.
  - Turns come from `final_transcript` (browser STT or typed) or `audio_chunk`/binary frames + `audio_end` (server STT, capped at 2 MB).
  - The caller ID arrives in a `start` frame, never in the URL, so raw numbers stay out of access logs. This was verified in the live uvicorn log.
  - Each turn:
    1. `handle_turn(..., commit_reply=False)`;
    2. `agent_reply`;
    3. a TTS task streaming `tts_chunk` (audio) or `tts_cue` (browser), each with `seq`, `text`, `char_offset` and `duration_ms`, then `tts_end`;
    4. a `latency` frame after the first TTS frame.
  - **Barge-in:**
    1. cancels the TTS task immediately (`tts_stop`; no further chunks — tested with slow mocked Sarvam);
    2. `reconcile_spoken()` commits **only the spoken prefix**:
       - the client's `text_spoken` if it is truly a prefix of what was streamed (`client_text`);
       - otherwise `audio_played_ms` walked over the segment durations (`playback_offset`);
       - the result is snapped to whole words.
    3. A `BARGE_IN` audit row records lengths only.
    4. Entities, pending offer and state are untouched.
    - `text_remaining` is never read. Forged `text_spoken` can't enter history, because the committed text is always a prefix of the server's own reply.
  - **Commit rules:**
    - `playback_done` commits the full reply.
    - The next turn without an ack commits the full reply first, or an elapsed-time estimate if it was still streaming.
    - On hang-up, the same rule applies.
  - Bad frames, unknown types, empty or too-long text, bad base64 and oversize audio each return `error{code}` while the socket stays usable. A stale `turn_id` on barge-in returns `STALE_TURN`.
- **`backend/voice/supervisor.py`**: `/ws/supervisor` plus `SupervisorHub`.
  - Each console gets a bounded queue that drops its oldest event, so a slow console never stalls a call.
  - `HELLO` replays the last 50 events.
  - **Every event goes through `pii_masker.mask_payload` inside `broadcast()`** (a single DPDP choke point).
  - Events:
    - `TRANSCRIPT_TURN` (USER, and AGENT with status SPEAKING→COMMITTED|INTERRUPTED)
    - `TOOL_CALL`
    - `STATE_TRANSITION`
    - `ESCALATION_ALERT`
    - `WHATSAPP_SYNC`
    - `WAITLIST_BACKFILL`
    - `LATENCY_METRIC`
  - `/api/chat/turn` and `/api/whatsapp/action` publish too.
- **Small edits to earlier stages:**
  - `handle_turn(commit_reply=True)` plus the result keys `reply_committed` and `previous_state`;
  - `apply_whatsapp_action` returns `previous_state`;
  - `agent/router.py` publishes to the hub;
  - `config.py` / `.env.example`: Sarvam and voice knobs;
  - `main.py`: registers the voice and supervisor routers.

## Verification Results
```
$ cd backend && pytest tests/test_stage4_voice_ws.py -v
26 passed in 2.05s   (5 repeated runs: 26/26 each)
  Scene 1 over the voice socket -> INTAKE ... BOOKED OPD-C12; tts_cue per sentence covering the reply;
      latency frame has stt_ms, gate1_ms, gate2_ms, llm_tool_ms, tts_first_byte_ms, total_e2e_ms
  Barge-in on the turn-2 slot offer: committed == text_spoken, "9:30 AM" (text_remaining) in no
      conversation_turns row, entities/state byte-identical, BARGE_IN audit has lengths only,
      next turn "11:30 ke baad" still offers 11:30
  Forged text_spoken -> playback_offset prefix; barge-in with nothing pending / stale turn id
  reconcile_spoken unit cases (0 ms, segment edges, mid-segment, mid-word snap, can't exceed streamed)
  Commit rules: next turn without playback_done, hang-up, handle_turn(commit_reply=False)
  Supervisor: 2 consoles get identical seq streams; HELLO replay; masked "my number is 98450 99887";
      Scene 3 CRITICAL ESCALATION_ALERT (no TOOL_CALL); Scene 2 WAITLIST_BACKFILL for pat_priya;
      REST chat + WhatsApp CONFIRM_VISIT -> STATE_TRANSITION BOOKED->PRE_VISIT; slow console never
      blocks a turn; broadcast masks unmasked producers
  Sarvam (MockTransport): STT -> transcript + turn, stt_ms > 0; TTS WAV chunks (1000 ms each, hi-IN,
      speaker anushka); barge-in at 500 ms cancels the stream and commits a prefix of sentence 1;
      STT 500 -> provider_fallback + stt_unavailable, call continues; TTS 503 -> browser cues;
      empty transcript -> confidence 0 -> clarify
  Bad frames keep the socket usable; end_call commits and closes

$ pytest -q
198 passed in 3.80s   (Stage 1: 16, Stage 2: 106, Stage 3: 50, Stage 4: 26)

Live (uvicorn :8765, temp DB, no keys, `websockets` client):
  Scene 1 with a real barge-in on turn 2 -> BOOKED OPD-C12;
  per-turn total_e2e_ms ≈ 214–217 ms, of which 210 ms is the client-reported stt_ms (pipeline ≈ 3–4 ms);
  supervisor got TRANSCRIPT_TURN 12, TOOL_CALL 6, STATE_TRANSITION 2, LATENCY_METRIC 4, WHATSAPP_SYNC 1;
  no raw number in the feed or the server log;
  /api/sessions/live_s1 shows the truncated AGENT turn 2.
```

## Not Verified
- **I haven't called the real Sarvam API**; it is tested only through a mocked transport.
  - I believe the request shapes match Sarvam's REST docs: STT multipart `file`/`model`/`language_code`; TTS JSON `text`/`target_language_code`/`speaker`/`model` → `audios[0]` base64 WAV.
  - With a real key, check those field names, the per-sentence latency, and the webm/opus support of the STT endpoint for browser `MediaRecorder` audio. A mismatch only triggers the browser fallback.
- No real microphone or browser test yet; that comes with the Stage 5 UI.

## Handoff Notes for Stage 5
- **VoiceCallerPane, default demo path, no keys:**
  1. Open `ws://localhost:8000/ws/voice/<id>` and send `{"type":"start","caller_phone":"+919845099887"}`.
  2. Run `webkitSpeechRecognition` (`lang` `hi-IN` for Hinglish, `en-IN` for English). On a final result, send `{"type":"final_transcript","text","confidence","stt_ms"}`.
  3. Speak each `tts_cue` in `seq` order with `speechSynthesis`, picking a female `hi-IN`/`en-IN` voice.
  4. Track `char_offset` plus the utterance `onboundary` `charIndex` so you know exactly how much text has been spoken.
  5. When the mic detects speech while speaking (or the barge-in button is pressed):
     - call `speechSynthesis.cancel()`;
     - send `barge_in {turn_id, audio_played_ms, text_spoken, text_remaining}`;
     - then send the new transcript.
  6. After the last cue ends, send `playback_done {turn_id}`.
  7. Show the `latency` frame in the HUD.
- **When `SARVAM_API_KEY` is set:**
  - play `tts_chunk.audio_b64` (WAV) in order;
  - optionally stream mic audio as `audio_chunk` + `audio_end`;
  - handle `stt_unavailable` by switching to Web Speech.
- **Session ids:** always adopt `session.session_id` from the server; a known caller is moved onto their existing journey.
- **SupervisorPane:**
  - Connect to `ws://localhost:8000/ws/supervisor` and render `HELLO.recent`, then the live events.
  - Key AGENT `TRANSCRIPT_TURN` by `(session_id, turn_id)` and replace the SPEAKING text with the COMMITTED or INTERRUPTED version.
  - Show `ESCALATION_ALERT` as the CRITICAL handoff card: `summary` (3 lines), `entities` and `urgency`.
  - Show `WAITLIST_BACKFILL` in the OPD tab.
- **Not yet broadcast:** the admin routes (doctor-delay toggle, follow-up trigger, seed reset). If the OPD Command tab needs live updates, publish from `admin/router.py` with `supervisor.hub.broadcast(...)`, or re-poll after the action.
- **WhatsAppPane:** listen for `WHATSAPP_SYNC` filtered by `patient_id`, or re-fetch messages; 1-tap buttons call `POST /api/whatsapp/action`.
