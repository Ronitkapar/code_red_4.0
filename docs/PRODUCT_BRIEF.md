# Product Brief — ArogyaDesk AI (Deliverable 06)

## 1. Target Users & Value Wedge

**ArogyaDesk AI** is a voice-first, bilingual/trilingual (English, Hindi, Hinglish) autonomous hospital receptionist and OPD operations layer built for Indian multi-specialty hospitals (100–500 beds).

| Stakeholder | Core Pain Point | ArogyaDesk Value Wedge |
| :--- | :--- | :--- |
| **Patients & Caregivers** | Long IVR trees, missed calls during peak 8–11 AM OPD rush, English-only bots that fail on Hinglish/Hindi, and repeating details across phone and WhatsApp. | Sub-second Indic voice intake (`saarika:v2.5` + `bulbul:v3`) with mid-sentence barge-in and instant WhatsApp OPD token, directions, and prep checklists. |
| **Front-Desk & Triage Nurses** | Overloaded phone lines mixing routine timing questions with genuine emergencies; zero context when a call is transferred. | **Fail-Closed Clinical Safety Twin**: emergencies and distressed callers bypass the AI in `<15 ms` (Gate 1) or semantic Gate 2 and arrive as a structured **Warm-Handoff Card** with masked entities and 1-click Takeover / Resolve. |
| **Hospital Administrators / COOs** | 12–18% OPD slot leakage from un-backfilled cancellations and no-shows; unrecovered follow-up revenue from ready lab reports; compliance risk from AI hallucinating clinical advice. | **Zero-Leakage OPD Revenue & Capacity Engine**: atomic `BEGIN IMMEDIATE` slot locking, instant waitlist `HELD` backfill on cancellations/reschedules, 1-click no-show & lab follow-up outreach, and live **₹ Revenue Protected** KPI tracking. |

---

## 2. AI vs. Deterministic vs. Human Responsibility Boundary

ArogyaDesk never relies on prompt-only guardrails. Every capability is partitioned across three strict layers:

| Domain | LLM / AI (`gemini-3.1-flash-lite` + `gemini-3.5-flash-lite`) | Deterministic Code (Python / SQLite) | Human Staff (Triage Nurse / Front Desk) |
| :--- | :--- | :--- | :--- |
| **Multilingual NLU & Phrasing** | Natural English, Hindi, and Hinglish turn phrasing; tool selection and slot/policy parameter extraction. | Language detection, barge-in spoken-text reconciliation (`reconcile_spoken`), and fixed safety scripts. | Complex multi-department coordination or bespoke patient exceptions. |
| **Clinical Safety & Advice** | Gate 2 semantic urgency classification (`NONE \| HIGH \| CRITICAL`) and paraphrased symptom/advice detection. | Gate 1 `<15 ms` regex circuit breaker; fail-closed `gate2_cleared` barrier blocking DB writes; post-generation `_output_guard` scanning for medication/diagnosis/reassurance. | All symptom triage, clinical advice, lab value interpretation, and emergency response (`CRITICAL` / `HIGH`). |
| **Scheduling & Capacity** | Conversational slot discovery and confirmation prompts. | `BEGIN IMMEDIATE` atomic slot locking, idempotency keys, cancellation/reschedule slot release, and automatic waitlist `HELD` backfill. | Doctor schedule overrides, OT delay announcements, and VIP/manual overrides. |
| **Privacy & Identity (DPDP)** | Never sees raw phone numbers or `patient_id`s (injected by `ToolRunner`). | Caller-ID scoping, 1-step shared-phone `phi_verified` gate before Billing/Lab disclosure, `other_patient_named` cross-patient block, regex PII masking, and append-only `audit_logs`. | Handling disputed identity or manual record corrections. |
| **Hospital Knowledge (RAG)** | Summarizes retrieved KB chunks with mandatory `[KB-...]` citations. | Unicode/Devanagari FTS5 + IDF retrieval with `0.6` confidence threshold and deterministic `NO_APPROVED_SOURCE` refusal. | Authoring and approving entries in `hospital_kb.json`. |

---

## 3. Production Deployment Architecture

| Layer | Local Hackathon Demo Scope | Production Hospital Deployment |
| :--- | :--- | :--- |
| **Telephony & Voice** | Browser `MediaRecorder` (`audio_chunk` / `audio_end`) + Web Speech fallback over `/ws/voice/{session_id}` + Sarvam REST `saarika:v2.5` & `bulbul:v3`. | SIP trunking via **Exotel / Ozonetel / Twilio India** with bidirectional WebSocket media streams (`wss://`) and streaming TTS for `<1,000 ms` mouth-to-ear p50. |
| **WhatsApp Channel** | In-app `WhatsAppPane` backed by `whatsapp_messages` and `/ws/supervisor`. | Official **WhatsApp Business API** (BSP such as Gupshup / Interakt / Meta Cloud API) with pre-approved **TRAI DLT / Meta utility templates** for OPD tokens, waitlist offers, and no-show outreach. |
| **HMS & ABDM Integration** | Local SQLite Mock HMS (`hms/service.py`) with 10 FHIR-aligned endpoints. | Adapter layer behind `hms/service.py` connecting to hospital HIS/HMS (Practo Insta, KareXpert, Bahmni, or **HL7 FHIR R4** endpoints) plus **ABDM (ABHA)** patient discovery and consent artifacts. |
| **Security & Auth** | Unauthenticated local demo endpoints (`/api/admin/*`, `/api/supervisor/*`, `/api/eval/*`) scoped to single-tenant demo seed DB. | **OIDC / SSO + RBAC** (Nurse, Supervisor, Admin roles), TLS termination, signed webhook verification (WhatsApp/telephony), and encrypted Postgres + KMS-backed secrets. |
| **DPDP Act 2023 Compliance** | Deterministic PII masking (`+91-XXXXXX4821`), shared-phone `phi_verified` gate, immutable `audit_logs` triggers. | Explicit voice/WhatsApp consent capture, configurable retention/purging schedules, India-region hosting (`asia-south1` / Mumbai), and zero PII in third-party LLM logs. |

---

## 4. 30 / 60 / 90-Day Pilot-to-Production Rollout

| Phase | Scope & Milestones | Measurable Success KPIs |
| :--- | :--- | :--- |
| **Days 1–30: Shadow & Outpatient Ops Pilot** | Integrate read-only HMS slot/queue APIs + hospital-approved `hospital_kb.json`; deploy on 1–2 high-volume departments (e.g., Cardiology, General Medicine) during daytime OPD hours with nurse supervisor console active. | `100%` critical red-flag recall; `0` unauthorized medical-advice leaks; `<15 ms` Gate 1 latency; `>= 85%` RAG citation accuracy. |
| **Days 31–60: Bidirectional Bookings & Leakage Shield** | Enable atomic write-back (booking, reschedule, cancel + waitlist `HELD` backfill), WhatsApp BSP templates, and 1-click no-show / unclaimed-lab recovery workflows. | `>= 65%` AI call containment without nurse takeover; `>= 25%` recovery of cancelled/no-show OPD slots; measurable `₹` OPD revenue protected per week. |
| **Days 61–90: Multi-Department & Streaming Voice Scale** | Connect SIP telephony trunk + streaming TTS; roll out across all OPD specialties + Diagnostics; enable ABHA linkage and automated weekly 55+ scenario regression runs. | `< 1,000 ms` p50 / `< 1,500 ms` p95 mouth-to-ear latency; `>= 75%` routine call containment; `< 2%` nurse escalation false-positive rate. |
