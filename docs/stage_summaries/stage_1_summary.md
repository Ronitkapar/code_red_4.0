# Stage 1 Summary

- **Status**: Complete
- **Completed At**: 2026-11-30

## What Was Built
- **Repo**: `git init` at project root, `.gitignore` (venv, node_modules, .next, *.db, .env). Nothing committed yet.
- **Backend** (`backend/`, FastAPI + aiosqlite, Python 3.13 venv at `backend/.venv`):
  - `requirements.txt`, `.env.example`, `pytest.ini`
  - `config.py` — env loading, `db_path()` (honours `DATABASE_URL`), in-memory `FAULTS`
  - `db.py` — 11 core tables + `opd_counters`, FKs, `UNIQUE(doctor_id, slot_time)`, `transaction()` = `BEGIN IMMEDIATE`
  - `seed.py` — deterministic `reset_and_seed()` (drop + recreate + insert in one transaction, ~5 ms) and `ensure_seeded()` for startup
  - `data/hospital_kb.json` — 12 vetted entries (10 from SEED_DATA.md + `KB-DIR-02` pharmacy/billing/parking, `KB-POL-05` visitor policy)
  - `hms/common.py`, `hms/service.py`, `hms/router.py` — 8 HMS tools; `admin/router.py` — admin endpoints; `main.py` — CORS for :3000, `GET /health`, `HMSError` handler
- **Endpoints**:
  - `GET /api/hms/patients` (FOUND / FOUND_MULTIPLE / NOT_FOUND), `POST /api/hms/patients` (phone+name dedupe → CREATED 201 / EXISTING 200)
  - `GET /api/hms/slots?dept&doctor_id&date&after` (delay_mins, expected_start, `alternates` when a doctor is delayed)
  - `POST /api/hms/appointments` (idempotency_key replay, atomic slot lock → 409 `SLOT_UNAVAILABLE`, OPD token, journey session, WhatsApp confirmation)
  - `PATCH /api/hms/appointments/{id}` (atomic swap + automatic waitlist backfill: freed slot → `HELD`, waitlist → `OFFERED`, WhatsApp offer)
  - `GET /api/hms/queue?appointment_id`, `GET /api/hms/records/{patient_id}`, `POST /api/hms/escalations` (session → `ESCALATED`)
  - `POST /api/admin/seed/reset`, `POST /api/admin/faults` (`hms_timeout`, `doctor_delay` + WhatsApp delay notices), `POST /api/admin/followups/trigger` (`UNCLAIMED_LAB_REPORT` | `NO_SHOW`)
- **Frontend** (`frontend/`): Next.js 15.5.29 App Router + React 19 + Tailwind v4 placeholder page (no mock data).

## Verification Results
```
$ cd backend && python3 -m seed
Seeded .../backend/data/arogyadesk.db in 3.7 ms
  doctors 5 · slots 13 · patients 4 · appointments 2 · waitlist 1 · lab_reports 3 · billing 4
  journey_sessions 1 · whatsapp_messages 1 · escalations 0 · audit_logs 0 · kb_entries 12

$ pytest tests/test_stage1_hms.py -v
16 passed in 0.23s
  (seed reset idempotency + state restore, concurrent double-booking 1×201/2×409, idempotency replay,
   Anita 10:00→16:00 reschedule ⇒ Priya offered 10:00, hms_timeout ⇒ 503 and no write, Ramesh ⇒ OPD-C12,
   lookup statuses, register dedupe, queue/delay, records, escalation during fault, delay alternates, follow-up)

Live: uvicorn main:app --port 8000 → /health ok, seed/reset 4.7 ms, /api/hms/slots OK,
      CORS preflight returns access-control-allow-origin: http://localhost:3000

$ cd frontend && npm run build  → compiled, / prerendered static
```

## Handoff Notes for Stage 2
- `POST /api/rag/query` is **not built** — Stage 2 owns `rag/retriever.py`. KB source: `backend/data/hospital_kb.json` (`entries[]` with `doc_id, title, category, content, tags`); `seed.load_kb()` reads it. Register the RAG router in `main.py`.
- `audit_logs` table exists but nothing writes to it yet; `write_audit_log` belongs in `safety/pii_masker.py`.
- `escalations.summary/reason/entities_json` and `whatsapp_messages.body` currently store raw text — wrap with the Stage 2 masker before broadcast/audit. `hms.common.mask_phone` is a minimal phone-only helper used for `journey_sessions.phone_masked`; Stage 2 may replace it with the full masker.
- `escalate_to_staff` is exempt from the `hms_timeout` fault on purpose (safety must not depend on HMS health).
- Accepting a waitlist offer = booking the HELD slot as the offered patient via `POST /api/hms/appointments` (already supported).
- See `docs/memory.md` for conventions (cwd = backend/, top-level imports, `HMSError`, schema additions).
