# ArogyaDesk AI

**Voice-first English / Hindi / Hinglish autonomous hospital receptionist & OPD operations console** built for **CodeRed'26 — Track 2, Problem Statement 01 (Cassette Labs)**.

---

## Core Capabilities

- **Safe-First Dual-Gate Voice OS**: Streaming voice over WebSockets (`/ws/voice/{session_id}`) with barge-in reconciliation, a `<15 ms` deterministic Gate 1 red-flag / distress / prompt-injection circuit breaker, Gate 2 semantic urgency classification, DPDP PII masking, and append-only audit logging.
- **Approved-Only Hospital RAG**: Local SQLite FTS5 + IDF-weighted confidence retrieval (`threshold = 0.6`) over `backend/data/hospital_kb.json` with Hinglish synonym expansion and clean refusal when no approved policy source matches.
- **Zero-Amnesia Voice + WhatsApp Continuity**: Single patient-journey state machine (`NEW → INTAKE → BOOKED → PRE_VISIT → IN_HOSPITAL → FOLLOW_UP | ESCALATED`) shared across voice calls and the in-app WhatsApp Companion.
- **OPD Command & Live Supervisor Console**: Real-time `/ws/supervisor` event stream with PII-masked transcripts, tool call traces, warm-handoff nurse takeover, atomic slot locking (`BEGIN IMMEDIATE`), automatic waitlist backfill on cancellations, fault injection (`hms_timeout`, doctor delay), and one-click follow-up recovery.
- **Embedded 50-Scenario Evaluation Suite**: Isolated per-scenario evaluation runner (`backend/eval/`) covering 7 categories (`RB`, `II`, `DC`, `DX`, `RF`, `RP`, `PS`) via CLI or the Evaluation Suite tab.

---

## Tech Stack

- **Backend**: Python 3.13, FastAPI, WebSockets, SQLite (FTS5 + `BEGIN IMMEDIATE` transactions), `httpx` (Gemini REST & Sarvam STT/TTS adapters with deterministic/browser fallbacks), `pytest`.
- **Frontend**: Next.js 15 (`15.5.29` App Router), React 19, TypeScript, Tailwind CSS v4, Web Speech API / WebSocket voice client.

---

## Project Structure

```text
.
├── AGENTS.md                 # Agent guardrails & stage workflow
├── backend/
│   ├── main.py               # FastAPI entrypoint & router wiring
│   ├── config.py             # Env config, isolated DB/fault ContextVars
│   ├── db.py                 # SQLite schema, FTS5, append-only audit triggers
│   ├── seed.py               # Deterministic demo seed & reset
│   ├── admin/                # Admin, OPD snapshot, demo script, takeover, seed reset
│   ├── agent/                # State machine, NLU, tools, replies, orchestrator
│   ├── data/                 # hospital_kb.json, demo_script.json, eval_50_scenarios.json
│   ├── eval/                 # 50-scenario evaluation runner, checks, API router
│   ├── hms/                  # Mock HMS service (atomic booking, waitlist, labs)
│   ├── rag/                  # Hospital policy retriever & /api/rag/query
│   ├── safety/               # Dual-gate safety classifier & PII masker
│   ├── tests/                # Stage 1–6 pytest suite (234 tests)
│   └── voice/                # Sarvam/browser providers, voice WS gateway, supervisor hub
├── docs/                     # Architecture, MVP spec, decisions, stage prompts & summaries
└── frontend/
    └── src/
        ├── app/              # Next.js App Router pages & global styles
        ├── components/       # 3-pane workspace, Voice, WhatsApp, Supervisor, OPD, Eval UI
        └── lib/              # Typed API client, WebSocket voice client, workspace store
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

Open `http://localhost:3000` in Chrome or Edge (for Web Speech API support).

---

## Testing & Evaluation

Run the full backend test suite (234 tests across Stages 1–6):

```bash
cd backend
source .venv/bin/activate
pytest tests/ -v
```

Run the 50-scenario evaluation suite from the CLI:

```bash
cd backend
python3 -m eval.runner --offline
```

Optional flags: `--category RF` (filter by category) and `--out data/eval_report.json` (export JSON report).

Frontend production build check:

```bash
cd frontend
npm run build
```

---

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [MVP Specification](docs/MVP_SPEC.md)
- [Locked Decisions](docs/DECISIONS.md)
- [Demo Flow](docs/DEMO_FLOW.md)
- [Seed Data](docs/SEED_DATA.md)
- [Working Memory & Contracts](docs/memory.md)
