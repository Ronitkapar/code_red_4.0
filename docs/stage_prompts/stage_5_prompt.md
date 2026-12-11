# Stage 5 Prompt — Unified 3-Pane Next.js Workspace (Voice, WhatsApp & Supervisor/OPD Console)

## Objective
Build the polished **3-Pane Next.js + Tailwind Workspace** connected live to the FastAPI backend so judges can experience Voice Call, Synced WhatsApp Companion, and Live Supervisor / OPD Command side-by-side in one browser tab.

## Reference Docs to Read
- `docs/DEMO_FLOW.md` (All 4 live demo scenes)
- `docs/ARCHITECTURE.md` (Frontend components & WS events)
- `docs/stage_summaries/stage_4_summary.md`

## Exact Deliverables
1. **Top Demo Bar**:
   - Product header (`ArogyaDesk AI`), quick caller-profile switcher (`New Caller: Ramesh`, `Returning: Anita`, `Urgent Demo`), **Reset Demo Data** button (`POST /api/admin/seed/reset`), and live latency badge (`p50 / Gate 1 ms`).
2. **Pane 1 — `VoiceCallerPane.tsx`**:
   - Start/End Call, live mic WebRTC/WebSpeech capture + quick Hinglish demo utterance buttons (for noisy hackathon hall backup!), live animated audio waveform, explicit **Interrupt / Barge-In** trigger, and live turn-by-turn conversation stream.
3. **Pane 2 — `WhatsAppPane.tsx`**:
   - Realistic mobile WhatsApp companion view synced via WebSocket to the active patient.
   - Displays booking confirmations, OPD token card, floor directions, fasting prep checklists, and working **1-Tap Action Buttons** (`Confirm Visit`, `Request Evening Slot`, `Mark Report Uploaded`) that call `POST /api/whatsapp/action` and update the shared state machine immediately.
4. **Pane 3 — `SupervisorPane.tsx` + `OpdCommandTab.tsx`**:
   - **Live Supervision Tab**: Active calls list, Patient-Journey State badge (`NEW → BOOKED → ESCALATED`), PII-masked live transcript, extracted entities card, tool-call JSON trace, and flashing **CRITICAL Warm-Handoff Cards** with a working **Take Over Call** button.
   - **OPD Flow & Leakage Shield Tab**: Toggle **Simulate HMS Timeout**, toggle **Dr. Rao 30-min OT Delay**, live **Waitlist Backfill Feed** (showing Priya Menon offered Anita's freed slot), and **Unclaimed Lab Reports** list with one-click **Trigger AI Follow-Up** button.
   - Placeholder tab for **50-Scenario Eval Suite** (wired in Stage 6).

## Verification Commands
```bash
cd frontend && npm run build
```
Manually verify `http://localhost:3000` with `uvicorn main:app --reload` running on port `8000`: test Reset Demo Data, Voice → WhatsApp sync, and CRITICAL escalation card.

## Handoff
Update `docs/progress.md`, `docs/memory.md`, and `docs/stage_summaries/stage_5_summary.md`.
