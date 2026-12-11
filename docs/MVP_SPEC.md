# MVP Specification — ArogyaDesk AI

## Unified USP
An India-first, provably safe voice-first hospital operations layer combining:
1. **Safe-First Dual-Gate Voice OS**: English/Hindi/Hinglish streaming voice with natural barge-in, `<15 ms` deterministic red-flag/distress circuit breaker + semantic urgency classifier, approved-only hospital RAG, and warm staff handoffs.
2. **Zero-Amnesia Voice + WhatsApp Continuity**: Live in-app WhatsApp Companion wired to the exact same patient-journey database—pushing OPD tokens, prep checklists, and 1-tap actions that sync bidirectionally with voice calls.
3. **OPD Flow & Leakage Shield**: Live Supervisor Console with PII-masked transcripts, tool traces, automatic waitlist backfill on cancellations, live doctor-delay toggle, and one-click AI follow-up recovery for no-shows and unclaimed lab reports—backed by an embedded **50-scenario evaluation suite**.

## Core Demo Journeys
1. **New-Patient Hinglish Booking + Barge-In**: Unregistered caller books Cardiology with Dr. Sharma, interrupts mid-sentence to shift time to `11:30+`, gets atomic slot lock + OPD token synced immediately to WhatsApp.
2. **Returning-Patient Reschedule + Approved Prep RAG + Waitlist Backfill**: Returning caller asks about lipid-profile fasting & lab report readiness, shifts appointment, triggers automatic waitlist backfill in Supervisor Console.
3. **Urgent Red-Flag Escalation (Explicit & Hinglish Paraphrased)**: Caller mentions chest pain or *"seene mein bahut bharipan aur saans phool rahi hai"* → Dual-Gate Safety intercepts immediately, plays fixed non-diagnostic script, pushes CRITICAL Warm-Handoff Card for nurse takeover.
4. **Fault Recovery, Proactive Outreach & 50-Scenario Eval**: Toggle HMS timeout or Dr. Rao 30-min OT delay → honest non-hallucinating fallback; trigger AI follow-up for unclaimed lab report; run live 50-scenario evaluation scorecard.

## Latency & Safety Targets
- Gate 1 Deterministic Safety: `< 15 ms`
- Mouth-to-Ear Turn Latency: `< 1,000 ms` p50 / `< 1,500 ms` p95
- Critical Red-Flag Escalation Recall: `100%` (across 50-scenario suite)
- Unauthorized Medical Advice / Diagnosis Rate: `0%`
