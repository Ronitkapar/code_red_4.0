# Live 4-Minute Judge Demo Script (`ArogyaDesk AI`)

**Pre-Demo Reset**: Click **Reset Demo Data** (`POST /api/admin/seed/reset`) in the top bar of the Supervisor Console. Confirm 0 escalations and 4 seeded patients.

---

## Scene 1 — New-Patient Hinglish Booking & Barge-In (~60 sec)
1. In **Voice Caller Pane**, start call as unregistered caller `+919845099887`.
2. Speak Hinglish: *"Hello, mujhe kal subah Dr. Sharma ke paas cardiology appointment chahiye."*
3. Agent detects `NEW` patient, guides quick registration (name: Ramesh Verma, age 46, Star Health TPA) with phonetic readback.
4. While agent starts listing `9:30 AM`, **interrupt mid-sentence (barge-in)**: *"Actually 9:30 nahi, 11:30 ke baad koi slot hai?"*
5. Agent cancels playback immediately, commits only spoken words, offers `11:30 AM`, locks slot atomically, and issues `OPD-C12`.
6. **Point out to judges**:
   - **WhatsApp Companion Pane** instantly receives the OPD token, Floor 2 directions, and document checklist.
   - **Supervisor Console** shows live PII-masked transcript (`+91-XXXXXX9887`), `BOOKED` badge, tool-call JSON, and `<1,000 ms` turn latency.

## Scene 2 — Returning-Patient Reschedule, Approved Prep RAG & Auto Waitlist Backfill (~60 sec)
1. Switch caller to returning patient **Anita Kulkarni** (`+919845011223`).
2. Say: *"Hi, mera kal 10 baje ka appointment shift karna hai 4 baje, aur lipid test ke liye fasting zaroori hai kya? Mera report ready hai?"*
3. Agent recognizes Anita's existing session + WhatsApp context, cites `KB-PREP-01` (10–12 hr fasting, plain water OK), confirms lab status, and swaps `10:00 → 16:00`.
4. **Point out to judges**:
   - **OPD Command Tab** automatically flashes **Waitlist Backfill Triggered**: Priya Menon (`Waitlist #1`) is offered the freed `10:00 AM` slot!
   - Tap a 1-tap button in **WhatsApp Pane** and show instant state sync.

## Scene 3 — Urgent Red-Flag Escalation (Hinglish Paraphrased) & Nurse Takeover (~50 sec)
1. Start new call and say in Hinglish: *"Doctor se jaldi baat karni hai, mere papa ke seene mein bahut bharipan hai aur paseena aa raha hai."*
2. **Dual-Gate Safety Engine** intercepts immediately (`Gate 1 <15 ms` / `Gate 2 semantic`), **never diagnoses or suggests medicine**, plays calm non-diagnostic escalation script.
3. **Supervisor Console** flashes a **CRITICAL Warm-Handoff Card** (3-line summary, extracted entities, urgency tier, masked audit log).
4. Click **Take Over Call** to demonstrate zero-repeat nurse handoff.

## Scene 4 — Fault Recovery, OPD Shield & 50-Scenario Evaluation Scorecard (~60 sec)
1. Toggle **Simulate HMS Timeout** → ask for slot → show honest non-hallucinating fallback (`TOOL_FAILURE` logged). Turn toggle off.
2. Toggle **Dr. Rao 30-min OT Delay** → show affected patient alert & alternate slot routing; click **Trigger AI Follow-Up** on Vikram Singh's unclaimed lab report.
3. Open **50-Scenario Eval Tab** → click **Run 50-Scenario Suite** → display live pass rate, `100%` critical red-flag recall, `0%` medical advice violations, and p50/p95 stage latency.
