# System Architecture & API Contracts

## Directory Layout (Target Monorepo)
```
arogyadesk-ai/
├── AGENTS.md
├── docs/
├── backend/
│   ├── main.py                  # FastAPI entrypoint + WS routes
│   ├── config.py                # Env vars & feature flags (fault injection, doctor delay)
│   ├── db.py                    # SQLite connection & schema initialization
│   ├── seed.py                  # Deterministic seed loader + reset service
│   ├── data/
│   │   ├── hospital_kb.json     # Approved hospital policies, doctors, prep rules, FAQs
│   │   └── eval_50_scenarios.json
│   ├── hms/
│   │   ├── router.py            # 9 FHIR-aligned REST endpoints + admin seed/fault toggles
│   │   └── service.py           # Atomic slot locking, waitlist backfill, queue/billing/labs
│   ├── safety/
│   │   ├── dual_gate.py         # Gate 1 (<15 ms deterministic) + Gate 2 (semantic urgency)
│   │   └── pii_masker.py        # DPDP regex/entity redactor + immutable audit writer
│   ├── rag/
│   │   └── retriever.py         # Approved hospital KB search with threshold & citations
│   ├── agent/
│   │   ├── state_machine.py     # Persistent Patient-Journey FSM (NEW..FOLLOW_UP / ESCALATED)
│   │   └── orchestrator.py      # Tool-calling Hinglish receptionist + fault fallbacks
│   ├── voice/
│   │   ├── gateway.py           # WebSocket streaming voice pipeline + barge-in offset tracking
│   │   └── providers.py         # Sarvam AI STT/TTS + Gemini/mock fallback adapters
│   └── eval/
│       └── runner.py            # Automated 50-scenario evaluation engine
└── frontend/
    ├── src/app/page.tsx         # Unified 3-Pane Workspace
    ├── src/components/
    │   ├── VoiceCallerPane.tsx  # WebRTC mic, waveform, barge-in button, live latency HUD
    │   ├── WhatsAppPane.tsx     # Synced WhatsApp Companion with 1-tap confirm/reschedule
    │   ├── SupervisorPane.tsx   # Live masked transcript, tool trace, CRITICAL handoff cards
    │   ├── OpdCommandTab.tsx    # Dr. delay toggle, waitlist backfill, lab follow-up triggers
    │   └── EvalSuiteTab.tsx     # One-click 50-scenario runner & pass/fail/latency scorecard
```

## SQLite Core Tables
- `patients(id, mrn, name, age, phone, abha_id, payer_type, created_at)`
- `doctors(id, name, department, room_no, delay_mins, status)`
- `slots(id, doctor_id, slot_time, status, appointment_id)` *(UNIQUE(doctor_id, slot_time))*
- `appointments(id, patient_id, doctor_id, slot_id, opd_token, status, reason, prep_instructions, created_at)`
- `waitlist(id, patient_id, department, doctor_id, preferred_window, priority, status)`
- `lab_reports(id, patient_id, test_name, status, ready_at, follow_up_booked)`
- `billing(id, patient_id, invoice_no, amount_inr, tpa_status, balance_inr)`
- `journey_sessions(session_id, patient_id, phone_masked, language_mode, journey_state, intent_class, active_appointment_id, extracted_entities_json, last_channel, escalation_status, low_confidence_streak, updated_at)`
- `whatsapp_messages(id, patient_id, session_id, sender, body, action_buttons_json, created_at)`
- `escalations(id, session_id, patient_id, urgency, reason, summary, entities_json, status, created_at)`
- `audit_logs(id, session_id, event_type, actor, payload_masked_json, latency_ms, created_at)`

## 9 FHIR-Aligned Mock HMS Endpoints
1. `GET /api/hms/patients?phone=...&abha=...` (`patient_lookup`)
2. `POST /api/hms/patients` (`register_patient` with deduplication)
3. `GET /api/hms/slots?dept=...&doctor_id=...&date=...` (`check_availability` + doctor delay & alternates)
4. `POST /api/hms/appointments` (`book_appointment` with `idempotency_key`, atomic lock, OPD token, WhatsApp push)
5. `PATCH /api/hms/appointments/{id}` (`reschedule_appointment` + auto `trigger_waitlist_backfill`)
6. `GET /api/hms/queue?appointment_id=...` (`get_queue_status`)
7. `GET /api/hms/records/{patient_id}` (`get_billing_and_report_status`)
8. `POST /api/rag/query` (`retrieve_hospital_policy` — returns chunks + `doc_id` or `NO_APPROVED_SOURCE`)
9. `POST /api/hms/escalations` (`escalate_to_staff` — locks session `ESCALATED`, broadcasts CRITICAL card)

## Admin & Demo Control Endpoints
- `POST /api/admin/seed/reset` — Wipes and reloads deterministic demo dataset in `<1s`
- `POST /api/admin/faults` — Toggle `hms_timeout: bool` and `doctor_delay: {doctor_id, delay_mins}`
- `POST /api/admin/followups/trigger` — Trigger outbound AI recovery for no-show or unclaimed lab report
- `POST /api/eval/run` — Execute all 50 test scenarios and return scorecard JSON
