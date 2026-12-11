# Architecture & Product Decisions Log

| ID | Decision | Rationale | Status |
| :--- | :--- | :--- | :--- |
| **D-01** | **Backend**: FastAPI (Python 3.11+, async WebSockets) + SQLite (`aiosqlite` / SQLAlchemy) | Fastest 24h hackathon iteration with native async audio streaming, atomic transactions, and zero external DB setup. | Locked |
| **D-02** | **Frontend**: Next.js (App Router) + React + Tailwind CSS | Single unified 3-pane workspace: WebRTC Voice Caller, Synced WhatsApp Companion, and Supervisor / OPD / Eval Console. | Locked |
| **D-03** | **Voice Stack**: Sarvam AI (`saarika` STT + `bulbul` TTS) with Gemini Live / browser Web Speech fallback | Indic-native ASR avoids Western STT collapse on Hindi/Hinglish (5.0% vs 34–84% WER); fallback ensures offline/demo resilience if API keys are missing. | Locked |
| **D-04** | **Dual-Gate Safety**: Gate 1 deterministic regex/lexicon (`<15 ms`) + Gate 2 semantic urgency classifier | Prompt-only LLMs miss 32–97% of escalations while regex-only misses paraphrases; hybrid catches both. | Locked |
| **D-05** | **Approved RAG**: Local SQLite FTS5 + keyword/semantic hybrid over vetted `data/hospital_kb.json` | Zero external vector DB ops; returns exact `doc_id` citations and deterministic `NO_APPROVED_SOURCE` refusal below threshold. | Locked |
| **D-06** | **Cross-Channel Sync**: In-app WhatsApp Companion simulator backed by the same `journey_sessions` & `whatsapp_messages` tables | Delivers 100% real two-way Voice ↔ WhatsApp state continuity without Meta Business / TRAI DLT approval delays. | Locked |
| **D-07** | **DPDP PII Masking**: Deterministic middleware redacting phone digits (`+91-XXXXXX4821`), ABHA, and Aadhaar before WebSocket broadcast & audit log storage | Prevents accidental PII leakage in supervisor feeds and satisfies CodeRed'26 safety criteria. | Locked |
| **D-08** | **Seed Loader & Reset**: Idempotent `backend/seed.py` + `POST /api/admin/seed/reset` | Guarantees every judge demo starts from a spotless, predictable hospital state in `<1 second`. | Locked |
