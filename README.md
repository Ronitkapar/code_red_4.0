# ArogyaDesk AI

**Voice-first English / Hindi / Hinglish autonomous hospital receptionist & OPD operations console** built for **CodeRed'26 — Track 2, Problem Statement 01 (Cassette Labs)**.

---

## Core Capabilities

- **Safe-First Dual-Gate Voice OS**: Streaming voice over WebSockets (`/ws/voice/{session_id}`) with `MediaRecorder` → Sarvam STT (`saarika:v2.5`) & TTS (`bulbul:v3`) plus Browser Web Speech fallback toggle, barge-in reconciliation, `<15 ms` Gate 1 red-flag / distress / prompt-injection circuit breaker, fail-closed parallel Gate 2 (`gemini-3.5-flash-lite` + heuristic) write barrier, post-generation `_output_guard`, and DPDP PII masking.
- **Shared-Phone PHI Guard & Multilingual RAG**: 1-step shared-phone identity verification (`phi_verified` on name/age) before disclosing billing or lab reports, plus Unicode/Devanagari FTS5 + IDF policy retrieval (`threshold = 0.6`) over `backend/data/hospital_kb.json` with Hindi/Hinglish synonym expansion and clean `NO_APPROVED_SOURCE` refusal.
- **Zero-Amnesia Voice + WhatsApp Continuity**: Single patient-journey state machine (`NEW → VERIFYING → INTAKE → BOOKED → PRE_VISIT → IN_HOSPITAL → FOLLOW_UP | ESCALATED → RESOLVED`) shared across voice calls and the bidirectional WhatsApp Companion (`cancel`, `decline_offer`, `book_followup`, `rebook`, and free-text persistence).
- **OPD Revenue Shield & Live Supervisor Console**: Real-time `/ws/supervisor` event stream with PII-masked transcripts, tool call traces, filterable **Audit History**, **Resolve & Return to AI** warm handoffs, live **Latency Budget HUD**, atomic slot locking (`BEGIN IMMEDIATE`) for bookings/reschedules/cancellations with automatic waitlist `HELD` backfill, live **Admin KPI Strip** (`₹ Revenue Protected`, containment %), and one-click **No-Show & Lab Follow-Up Recovery**.
- **Dual-Mode 55-Scenario Evaluation Suite**: Isolated per-scenario evaluation runner (`backend/eval/`) covering 7 categories (`RB`, `II`, `DC`, `DX`, `RF`, `RP`, `PS`) in both **Deterministic Offline** and **Live Gemini** modes, plus a 5-utterance live Sarvam voice smoke benchmark and saved-report switching in the Evaluation Suite tab.

---

## Tech Stack

- **Backend**: Python 3.13, FastAPI, WebSockets, SQLite (FTS5 + `BEGIN IMMEDIATE` transactions + append-only audit triggers), `httpx` (Gemini `gemini-3.1-flash-lite` / `gemini-3.5-flash-lite` & Sarvam `saarika:v2.5` / `bulbul:v3` adapters with deterministic/browser fallbacks), `pytest`.
- **Frontend**: Next.js 15 (`App Router`), React 19, TypeScript, Tailwind CSS v4, `MediaRecorder` + Web Speech API / WebSocket voice client.

---

## Project Structure

```text
.
├── AGENTS.md                 # Agent guardrails & workflow
├── backend/
│   ├── main.py               # FastAPI entrypoint, /health & WS routes
│   ├── config.py             # Env config, isolated DB/fault ContextVars
│   ├── db.py                 # SQLite schema, FTS5, append-only audit triggers
│   ├── seed.py               # Deterministic demo seed & reset
│   ├── admin/                # Admin KPIs, OPD snapshot, audit history, faults, no-shows, takeover/resolve
│   ├── agent/                # State machine, NLU, 10-tool ToolRunner, replies, orchestrator
│   ├── data/                 # hospital_kb.json, eval_50_scenarios.json (55 scenarios), saved reports
│   ├── eval/                 # 55-scenario dual-mode runner, voice_smoke.py, checks, /api/eval/*
│   ├── hms/                  # Mock HMS service (atomic book/reschedule/cancel, waitlist, labs)
│   ├── rag/                  # Unicode/Devanagari hospital policy retriever & /api/rag/query
│   ├── safety/               # Dual-gate safety classifier & DPDP PII masker
│   ├── tests/                # Stage 1–6 + Milestone A & B pytest suite
│   └── voice/                # Sarvam/browser providers, voice WS gateway, supervisor hub
├── docs/                     # Architecture, Evaluation Report, Product Brief, Demo Flow, Memory
└── frontend/
    └── src/
        ├── app/              # Next.js App Router pages & global styles
        ├── components/       # 3-pane workspace, Voice, WhatsApp, Supervisor, OPD, Eval UI
        └── lib/              # Typed API client, MediaRecorder voice client, workspace store
```

---

## Quick Start

### 1. Backend (`http://localhost:8000`)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

`GEMINI_API_KEY` and `SARVAM_API_KEY` in `backend/.env` are optional:
- Without `GEMINI_API_KEY`, the agent runs in deterministic demo mode and Gate 2 uses its local heuristic.
- Without `SARVAM_API_KEY`, voice uses the browser Web Speech fallback.

Seed the database and start the API server:

```bash
python3 -m seed
uvicorn main:app --reload --port 8000
```

### 2. Frontend (`http://localhost:3000`)

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

Open `http://localhost:3000` in Chrome or Edge (for `MediaRecorder` / Web Speech API support).

---

## Testing & Evaluation

Run the full backend test suite (Stages 1–6 + Milestones A & B):

```bash
cd backend
.venv/bin/pytest tests/ -q
```

Run the 55-scenario evaluation suite from the CLI:

```bash
cd backend
.venv/bin/python -m eval.runner --offline --out data/eval_report_deterministic.json
.venv/bin/python -m eval.runner --pace-s 5.0 --retry-429 --out data/eval_report_live_gemini.json
.venv/bin/python -m eval.voice_smoke --out data/voice_smoke_benchmark.json
```

Frontend typecheck and production build:

```bash
cd frontend
npx tsc --noEmit && npm run build
```

---

## Documentation

- [Architecture (Deliverable 04)](docs/ARCHITECTURE.md)
- [Evaluation Report (Deliverable 05)](docs/EVALUATION_REPORT.md)
- [Product Brief (Deliverable 06)](docs/PRODUCT_BRIEF.md)
- [Live Demo Flow](docs/DEMO_FLOW.md)
- [MVP Specification](docs/MVP_SPEC.md)
- [Locked Decisions](docs/DECISIONS.md)
- [Seed Data](docs/SEED_DATA.md)
- [Working Memory & Contracts](docs/memory.md)
