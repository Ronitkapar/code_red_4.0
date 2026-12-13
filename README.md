# ArogyaDesk AI

**Voice-first English / Hindi / Hinglish autonomous hospital receptionist & OPD operations console** built for **CodeRed'26 — Track 2, Problem Statement 01 (Cassette Labs)**.

### Try the reception demo

Start both servers with the [quick start](#quick-start), then open [Voice desk](http://localhost:3000/). Both `/` and `/console` open the same workspace. Use fictional data only.

1. Pick **New booking** and select **Play all**. The caller uses recorded lines. **Start call** gives you manual control with a microphone, typed messages or individual lines.
2. Follow the booking in **Live monitor**. Open **Activity** for the tool calls and **Timing** for the latest response.
3. Open **WhatsApp** to confirm the visit. Return to **Voice desk** and end the call before changing scenarios.

The [demo walkthrough](docs/DEMO_FLOW.md) covers rescheduling, staff takeover, fault simulation and evaluations. **Reset demo** replaces the shared demo data and ends every active call.

---

## Core Capabilities

- **Safe-First Dual-Gate Voice OS**: Streaming voice over WebSockets (`/ws/voice/{session_id}`) with `MediaRecorder` → Sarvam STT (`saarika:v2.5`) & TTS (`bulbul:v3`) plus Browser Web Speech fallback toggle, barge-in reconciliation, `<15 ms` Gate 1 red-flag / distress / prompt-injection circuit breaker, fail-closed parallel Gate 2 (`gemini-3.5-flash-lite` + heuristic) write barrier, post-generation `_output_guard`, and DPDP PII masking.
- **Shared-Phone PHI Guard & Multilingual RAG**: 1-step shared-phone identity verification (`phi_verified` on name/age) before disclosing billing or lab reports, plus Unicode/Devanagari FTS5 + IDF policy retrieval (`threshold = 0.6`) over `backend/data/hospital_kb.json` with Hindi/Hinglish synonym expansion and clean `NO_APPROVED_SOURCE` refusal.
- **Zero-Amnesia Voice + WhatsApp Continuity**: Single patient-journey state machine (`NEW → VERIFYING → INTAKE → BOOKED → PRE_VISIT → IN_HOSPITAL → FOLLOW_UP | ESCALATED → RESOLVED`) shared across voice calls and the bidirectional WhatsApp Companion (`cancel`, `decline_offer`, `book_followup`, `rebook`, and free-text persistence).
- **Live monitor and OPD operations** use the `/ws/supervisor` event stream for masked transcripts, tool calls, timing, staff handoffs and audit history. The outpatient view shows doctor delays, waitlist offers, missed visits, report follow-ups and estimated revenue protected.
- **Dual-Mode 55-Scenario Evaluation Suite**: Isolated per-scenario evaluation runner (`backend/eval/`) covering 7 categories (`RB`, `II`, `DC`, `DX`, `RF`, `RP`, `PS`) in both **Deterministic Offline** and **Live Gemini** modes, plus a 5-utterance live Sarvam voice smoke benchmark and saved-report switching in the Evaluation Suite tab.

---

## Tech Stack

- **Backend**: Python 3.13, FastAPI, WebSockets, SQLite (FTS5 + `BEGIN IMMEDIATE` transactions + append-only audit triggers), `httpx` (Gemini `gemini-3.1-flash-lite` / `gemini-3.5-flash-lite` & Sarvam `saarika:v2.5` / `bulbul:v3` adapters with deterministic/browser fallbacks), `pytest`.
- **Frontend** uses Next.js 15, React 19, TypeScript, CSS, locally bundled Inter, Lucide icons, `MediaRecorder` and browser speech APIs.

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
        ├── desk/             # Views, navigation, shared controls, useCall and useHospital
        └── lib/              # REST client, API types, speech and WebSocket transport
```

---

## Quick Start

On Windows with the dependencies already installed, run these commands from the repository root in two PowerShell windows. This example uses port 8010 to leave 8000 available for other services.

```powershell
# Window 1
Set-Location backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8010
```

```powershell
# Window 2
Set-Location frontend
$env:NEXT_PUBLIC_API_BASE_URL = "http://127.0.0.1:8010"
npm.cmd run dev
```

For a fresh installation use the steps below. The API defaults to port 8000. When changing it, set `NEXT_PUBLIC_API_BASE_URL` before starting Next.js or creating a production build.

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

Start the API server. It seeds an empty database automatically.

```bash
uvicorn main:app --reload --port 8000
```

### 2. Frontend (`http://localhost:3000`)

```bash
cd frontend
npm ci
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
