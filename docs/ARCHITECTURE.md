# System Architecture & API Contracts

## 1. End-to-End System & Voice Pipeline

```mermaid
flowchart TD
    Caller["Browser Caller (MediaRecorder / Web Speech)"] -->|"WS /ws/voice/{session_id}"| Gateway["Voice Gateway (gateway.py)"]
    Gateway -->|"audio_chunk + audio_end"| STT["Sarvam STT (saarika:v2.5) / Browser STT"]
    STT -->|"transcript + confidence"| G1["Gate 1 Regex Circuit Breaker (<15 ms)"]

    G1 -->|"CRITICAL / SECURITY_BLOCK"| Fixed["Fixed Non-Diagnostic Script"]
    G1 -->|"ALLOW"| Parallel["Parallel Fail-Closed Barrier"]

    subgraph Parallel["Parallel Gate 2 + Speculative Engine"]
        G2["Gate 2 Semantic Veto (gemini-3.5-flash-lite + heuristic)"]
        Orch["Orchestrator (gemini-3.1-flash-lite / DeterministicEngine)"]
        TR["ToolRunner (10-Tool Whitelist + gate2_cleared Event)"]
        Orch --> TR
    end

    G2 -->|"ESCALATE / REFUSE_ADVICE"| Cancel["Cancel Speculative Engine + Fixed Script"]
    G2 -->|"ALLOW -> gate2_cleared.set()"| HMS["Atomic SQLite HMS (BEGIN IMMEDIATE) & Unicode FTS5 RAG"]
    TR -->|"Wait for gate2_cleared on DB writes"| HMS

    HMS --> OutGuard["Post-Generation _output_guard (advice_violations + drug check)"]
    Cancel --> Fixed
    OutGuard -->|"Safe Reply"| TTS["Sarvam TTS (bulbul:v3) / Browser speechSynthesis"]
    Fixed --> TTS

    TTS -->|"tts_chunk / tts_cue + barge_in"| BargeIn["Barge-In reconcile_spoken()"]
    BargeIn -->|"Commit spoken turns"| DB["SQLite (journey_sessions, whatsapp_messages, escalations, audit_logs)"]
    DB -->|"Masked Events"| SupWS["Supervisor Hub (/ws/supervisor)"]
    DB -->|"Bidirectional Sync"| WA["WhatsApp Companion Pane"]
```

---

## 2. Patient-Journey FSM & Cross-Channel Handoffs

```mermaid
stateDiagram-v2
    [*] --> NEW : "Incoming Voice Call / WhatsApp"
    NEW --> VERIFYING : "No caller_phone (ask 10-digit mobile)"
    NEW --> INTAKE : "patient_lookup NOT_FOUND / booking started"
    VERIFYING --> INTAKE : "Phone provided -> lookup / register_patient"
    VERIFYING --> BOOKED : "Returning patient with active booking"

    INTAKE --> BOOKED : "book_appointment (atomic slot lock + OPD token)"
    BOOKED --> PRE_VISIT : "WhatsApp CONFIRM / prep checklist"
    BOOKED --> BOOKED : "reschedule_appointment (freed slot -> waitlist HELD)"
    BOOKED --> NEW : "cancel_appointment (freed slot -> waitlist HELD)"
    PRE_VISIT --> IN_HOSPITAL : "ARRIVED intent (queue + room)"
    IN_HOSPITAL --> FOLLOW_UP : "Lab READY / NO_SHOW outreach"
    FOLLOW_UP --> BOOKED : "WhatsApp 1-tap BOOK_FOLLOWUP"

    state "PHI Gate (phi_verified = false)" as PHIGate
    BOOKED --> PHIGate : "BILLING / REPORT_STATUS on shared phone"
    PHIGate --> BOOKED : "1-step name/age match -> phi_verified = true"

    NEW --> ESCALATED : "Gate 1/2 CRITICAL/HIGH or CALLER_DISTRESS"
    INTAKE --> ESCALATED : "Gate 1/2 Red Flag or 2x REPEATED_CONFUSION"
    BOOKED --> ESCALATED : "Gate 1/2 Red Flag or HUMAN_TRANSFER_REQUEST"
    ESCALATED --> RESOLVED : "POST /api/supervisor/escalations/{id}/resolve (return_to_ai)"
    RESOLVED --> INTAKE : "AI resumes session"
```

---

## 3. Directory Layout

```text
CodeRed26_ArogyaDesk_MVP_Build_Docs/
├── AGENTS.md
├── README.md
├── docs/
│   ├── ARCHITECTURE.md           # Deliverable 04 (this file)
│   ├── EVALUATION_REPORT.md      # Deliverable 05 (55-scenario & live voice benchmarks)
│   ├── PRODUCT_BRIEF.md          # Deliverable 06 (value wedge, boundaries, rollout)
│   ├── MVP_SPEC.md
│   ├── DECISIONS.md
│   ├── DEMO_FLOW.md
│   └── SEED_DATA.md
├── backend/
│   ├── main.py                   # FastAPI entrypoint, /health, WS routes
│   ├── config.py                 # Env config, isolated() ContextVars for eval
│   ├── db.py                     # SQLite schema, FTS5, append-only audit triggers
│   ├── seed.py                   # Deterministic seed loader + reset service
│   ├── admin/                    # /api/admin/* (opd, kpis, audit, faults, no-shows, seed)
│   ├── agent/                    # State machine, NLU, 10-tool ToolRunner, replies, orchestrator
│   ├── data/                     # hospital_kb.json, eval_50_scenarios.json (55 scenarios), reports
│   ├── eval/                     # Dual-mode runner, checks, voice_smoke.py, /api/eval/*
│   ├── hms/                      # Mock HMS service (atomic booking/cancel, waitlist, labs)
│   ├── rag/                      # Unicode/Devanagari FTS5 + IDF policy retriever
│   ├── safety/                   # Gate 1/2 dual_gate.py + DPDP pii_masker.py
│   ├── tests/                    # Stage 1–6 + Milestone A & B pytest suites
│   └── voice/                    # Sarvam/browser providers, /ws/voice, /ws/supervisor
└── frontend/
    └── src/
        ├── app/                  # Next.js App Router pages & global styles
        ├── components/           # VoiceCallerPane, WhatsAppPane, SupervisorPane, OpdCommandTab, EvalSuiteTab
        └── lib/                  # Typed API client, voiceClient.ts (MediaRecorder), workspace.tsx
```

---

## 4. SQLite Core Tables

- `patients(id, mrn, name, age, phone, abha_id, payer_type, created_at)`
- `doctors(id, name, department, room_no, delay_mins, status)`
- `slots(id, doctor_id, slot_time, status, appointment_id)` *(UNIQUE(doctor_id, slot_time))*
- `appointments(id, patient_id, doctor_id, slot_id, opd_token, status, reason, prep_instructions, created_at)`
- `waitlist(id, patient_id, department, doctor_id, preferred_window, priority, status)`
- `lab_reports(id, patient_id, test_name, status, ready_at, follow_up_booked)`
- `billing(id, patient_id, invoice_no, amount_inr, tpa_status, balance_inr)`
- `journey_sessions(session_id, patient_id, phone_masked, language_mode, journey_state, intent_class, active_appointment_id, extracted_entities_json, last_channel, escalation_status, low_confidence_streak, phi_verified, updated_at)`
- `whatsapp_messages(id, patient_id, session_id, sender, body, action_buttons_json, created_at)`
- `escalations(id, session_id, patient_id, urgency, reason, summary, entities_json, status, resolved_at, created_at)`
- `audit_logs(id, session_id, event_type, actor, payload_masked_json, latency_ms, created_at)` *(SQLite triggers forbid UPDATE/DELETE)*

---

## 5. FHIR-Aligned Mock HMS & RAG Endpoints

1. `GET /api/hms/patients?phone=...&abha=...` (`patient_lookup`)
2. `POST /api/hms/patients` (`register_patient` with deduplication & `phi_verified = 1`)
3. `GET /api/hms/slots?dept=...&doctor_id=...&date=...` (`check_availability` + doctor delay & alternates)
4. `POST /api/hms/appointments` (`book_appointment` with `idempotency_key`, `BEGIN IMMEDIATE` atomic lock, OPD token, WhatsApp push)
5. `PATCH /api/hms/appointments/{id}` (`reschedule_appointment` + automatic waitlist `HELD` backfill)
6. `POST /api/hms/appointments/{id}/cancel` (`cancel_appointment` + atomic slot release + waitlist `HELD` backfill)
7. `GET /api/hms/queue?appointment_id=...` (`get_queue_status`)
8. `GET /api/hms/records/{patient_id}` (`get_billing_and_report_status`)
9. `POST /api/rag/query` (`retrieve_hospital_policy` — Unicode FTS5 + Devanagari/Hinglish synonym expansion, `threshold = 0.6`, exact `doc_id` citations or `NO_APPROVED_SOURCE`)
10. `POST /api/hms/escalations` (`escalate_to_staff` — locks session `ESCALATED`, broadcasts CRITICAL/HIGH card)

---

## 6. Admin, Supervisor, Voice & Evaluation Endpoints

- `GET /health` — Server status, `sarvam_stt_enabled`, and active STT/TTS provider names
- `POST /api/admin/seed/reset` — Wipes and reloads deterministic demo dataset in `<1s`
- `GET /api/admin/opd` — Live OPD snapshot (doctors, slots, waitlist, lab reports, `no_shows`, escalations)
- `GET /api/admin/kpis` — Live containment %, escalation breakdown, recovered slots, and `revenue_protected_inr`
- `GET /api/admin/audit?session_id=&limit=50` — Newest-first PII-masked audit history
- `POST /api/admin/faults` — Toggle `hms_timeout: bool` and `doctor_delay: {doctor_id, delay_mins}`
- `POST /api/admin/followups/trigger` — Trigger outbound AI recovery for unclaimed lab report
- `POST /api/admin/no-shows/{appointment_id}/recover` — Trigger WhatsApp outreach for `NO_SHOW` appointment
- `POST /api/supervisor/escalations/{id}/takeover` — Nurse takeover (`TAKEN_OVER`)
- `POST /api/supervisor/escalations/{id}/resolve` — Resolve escalation (`RESOLVED`) and optionally return session to AI
- `POST /api/eval/run` — Execute the 55-scenario suite on an isolated temp DB
- `GET /api/eval/reports` & `GET /api/eval/reports/{mode}` — List and fetch saved `deterministic` and `live_gemini` reports
- `GET /api/eval/report/latest` — Fetch the latest in-memory evaluation run (`404 NO_EVAL_RUN` if none)
