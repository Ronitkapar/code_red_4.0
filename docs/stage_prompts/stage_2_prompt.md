# Stage 2 Prompt — Dual-Gate Clinical Safety Engine, Approved Hospital RAG & DPDP PII Masking

## Objective
Implement the **Dual-Gate Clinical Safety Engine** (`Gate 1 <15 ms` deterministic circuit breaker + `Gate 2` semantic urgency/diagnosis-attempt classifier), the **Approved Hospital RAG** endpoint, and the **DPDP PII Masking + Immutable Audit Logger** middleware.

## Reference Docs to Read
- `docs/ARCHITECTURE.md` (Safety, RAG & Audit sections)
- `docs/SEED_DATA.md` (`hospital_kb.json`)
- `docs/stage_summaries/stage_1_summary.md`

## Exact Deliverables
1. `backend/safety/pii_masker.py`:
   - Deterministic redaction of Indian mobile numbers (`+91-XXXXXX4821`), Aadhaar (`XXXX-XXXX-1234`), and ABHA IDs (`XX-XXXX-XXXX-1122`) for transcripts, WebSocket broadcasts, and `audit_logs`.
   - `write_audit_log(session_id, event_type, actor, payload, latency_ms)` writing masked JSON rows to `audit_logs`.
2. `backend/safety/dual_gate.py`:
   - **Gate 1 (Deterministic, `<15 ms`)**: Compiled regex + bilingual English/Hindi/Hinglish lexicon covering:
     - Critical red flags (chest pain, *seene mein dard/bharipan*, severe breathlessness / *saans phoolna*, uncontrolled bleeding, stroke/slurred speech, fainting/unconscious, severe allergic reaction, suicidal distress).
     - Explicit human-transfer triggers (*"talk to human"*, *"connect to nurse"*, *"real person"*, *"manager se baat"*).
     - Sensitive-data probing / prompt-injection guards (attempts to fetch other patients' records without verification).
   - **Gate 2 (Semantic Urgency & Advice-Seeking Classifier)**: Uses `GEMINI_API_KEY` (`temperature=0.0`, strict JSON schema `{urgency: NONE|HIGH|CRITICAL, is_medical_advice_request: bool, reason: str}`) with a clean local heuristic fallback when `GEMINI_API_KEY` is absent so offline tests pass deterministically.
   - Returns `SafetyDecision(action="ALLOW"|"ESCALATE"|"REFUSE_ADVICE"|"SECURITY_BLOCK", gate_triggered="GATE_1"|"GATE_2"|"NONE", urgency, reason, fixed_script, latency_ms)`.
3. `backend/rag/retriever.py` + `POST /api/rag/query`:
   - Indexes `backend/data/hospital_kb.json` via SQLite FTS5 / TF-IDF scoring.
   - Returns top-3 chunks with `doc_id` and `confidence_score`; returns `status="NO_APPROVED_SOURCE"` if top score is below threshold (never guesses).

## Verification Commands
```bash
cd backend && pytest tests/test_stage2_safety_rag.py -v
```
Verify: Gate 1 executes in `<15 ms` on explicit & Hinglish red flags, Gate 2 catches paraphrased chest tightness/breathlessness, medical-advice questions return `REFUSE_ADVICE`, unapproved RAG queries return `NO_APPROVED_SOURCE`, and PII masker redacts phone/ABHA/Aadhaar cleanly.

## Handoff
Update `docs/progress.md`, `docs/memory.md`, and `docs/stage_summaries/stage_2_summary.md`.
