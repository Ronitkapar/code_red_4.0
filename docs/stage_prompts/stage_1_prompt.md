# Stage 1 Prompt — Repo Scaffold, SQLite Schema, Seed Loader & 9 FHIR Mock HMS APIs

## Objective
Create the monorepo scaffold (`backend/` + `frontend/`), initialize the SQLite database schema, build the deterministic seed loader/reset endpoint, and implement all **9 FHIR-aligned Mock HMS REST endpoints** plus admin fault-injection toggles.

## Reference Docs to Read
- `docs/DECISIONS.md`
- `docs/ARCHITECTURE.md` (Directory Layout, SQLite Core Tables, 9 HMS Endpoints, Admin Endpoints)
- `docs/SEED_DATA.md` (All doctors, slots, patients, waitlist, lab reports, billing, and `hospital_kb.json`)

## Exact Deliverables
1. `backend/requirements.txt` (`fastapi`, `uvicorn`, `pydantic`, `aiosqlite`, `pytest`, `httpx`, `python-dotenv`).
2. `backend/db.py` creating all 11 SQLite tables with foreign keys and `UNIQUE(doctor_id, slot_time)` on `slots`.
3. `backend/seed.py` populating the exact dataset from `docs/SEED_DATA.md` + `backend/data/hospital_kb.json` (all 12 vetted hospital knowledge entries).
4. `backend/hms/service.py` & `backend/hms/router.py` exposing:
   - `GET /api/hms/patients` (`patient_lookup` with `FOUND`, `FOUND_MULTIPLE`, `NOT_FOUND`)
   - `POST /api/hms/patients` (`register_patient` with phone+name dedupe)
   - `GET /api/hms/slots` (`check_availability` returning doctor `delay_mins` + alternate specialist slots if delayed)
   - `POST /api/hms/appointments` (`book_appointment` with `idempotency_key`, atomic SQLite transaction, OPD token generation, and `whatsapp_messages` insert)
   - `PATCH /api/hms/appointments/{id}` (`reschedule_appointment` swapping slots atomically and auto-triggering waitlist backfill for the freed slot)
   - `GET /api/hms/queue` (`get_queue_status`)
   - `GET /api/hms/records/{patient_id}` (`get_billing_and_report_status`)
   - `POST /api/hms/escalations` (`escalate_to_staff`)
   - `POST /api/admin/seed/reset`, `POST /api/admin/faults` (`hms_timeout`, `doctor_delay`), `POST /api/admin/followups/trigger`
5. `backend/main.py` mounting routers + CORS for `http://localhost:3000` + `GET /health`.
6. Minimal `frontend/` Next.js + Tailwind scaffold (`package.json`, `src/app/page.tsx` placeholder).

## Verification Commands
```bash
cd backend && python3 -m seed
pytest tests/test_stage1_hms.py -v
```
Write `backend/tests/test_stage1_hms.py` verifying: seed reset idempotency, atomic double-booking prevention, reschedule auto-waitlist backfill (`pat_anita` → `pat_priya`), and `hms_timeout` fault toggle returning HTTP 503.

## Handoff
Update `docs/progress.md`, `docs/memory.md`, and `docs/stage_summaries/stage_1_summary.md`.
