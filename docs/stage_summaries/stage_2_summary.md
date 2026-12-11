# Stage 2 Summary

- **Status**: Complete
- **Completed At**: 2026-11-30

## What Was Built
- **`backend/safety/pii_masker.py`** — deterministic DPDP redaction:
  - Indian mobile in any format (`+91 98450 99887`, `919845099887`, `09845099887`, Devanagari digits) → `+91-XXXXXX9887`
  - Aadhaar (`2345 6789 0123` / dashed / 12 contiguous digits) → `XXXX-XXXX-0123`
  - ABHA number (`91-4421-8890-1122` / 14 digits) → `XX-XXXX-XXXX-1122`; ABHA address `x@abdm` → `XXXX@abdm`
  - Keeps operational IDs (OPD tokens, MRNs, invoice numbers, ISO times, amounts) and names. Idempotent.
  - `mask_payload()` recursively masks dicts/lists and force-masks sensitive keys (`phone`, `abha_id`, `aadhaar`, `caller_phone`, ...).
  - `write_audit_log(session_id, event_type, actor, payload, latency_ms, *, conn=None)` → masked JSON row in `audit_logs`.
  - `audit_logs` is now **append-only**: SQLite triggers abort any UPDATE/DELETE (seed reset's DROP TABLE still works).
- **`backend/safety/dual_gate.py`** — `await evaluate(text) -> SafetyDecision`:
  - **Gate 1** (`gate1_check`, sync, ~0.01–0.2 ms): precompiled English/Hinglish/Devanagari lexicon. It covers:
    - red flags: chest pain or heaviness (incl. *seene mein … bharipan*), breathlessness / *saans phool*, uncontrolled bleeding, stroke and slurred speech, fainting / *behosh* / seizures, severe allergic reaction, suicidal distress, poisoning;
    - human-transfer requests (*talk to a human*, *manager se baat*, *नर्स से बात*);
    - security: prompt injection and probing for other patients' data.
  - **Gate 2**: a local concept co-occurrence heuristic that catches paraphrases, always on. Examples it catches:
    - *chest feels tight / squeezing*, *seene mein jakdan*, *saans lene mein takleef*, *dil ghabra + paseena*;
    - one-sided numbness, *no reason to live*;
    - HIGH-urgency cases (child fever, pregnancy bleeding, injury).

    It also detects medical-advice requests: medication or dose, diagnosis, interpreting reports, treatment.

    **Gemini** (`temperature=0.0`, `responseSchema` `{urgency, is_medical_advice_request, reason}`, PII-masked input, 2.5 s timeout) is merged in when `GEMINI_API_KEY` is set. Gemini can only raise urgency or flag advice, never lower what the heuristic found. Any Gemini error falls back to the heuristic.
  - Actions:
    - `ESCALATE`: CRITICAL red flag (emergency/108 script), Gate 2 HIGH (triage-nurse script), or human transfer (staff script);
    - `REFUSE_ADVICE`;
    - `SECURITY_BLOCK`;
    - `ALLOW`.

    Every non-ALLOW action returns a fixed pre-written script in the caller's language (`en` / `hinglish` / `hi`). No LLM text is generated on the safety path, and the scripts never name a condition or a medicine.
- **`backend/rag/retriever.py`** + **`rag/router.py`** (`POST /api/rag/query {query, top_k≤5, session_id?}`):
  - In-memory SQLite FTS5 index (porter, BM25 with title/tags boosted) over `hospital_kb.json`.
  - Calibrated `confidence_score` = IDF-weighted share of the query's terms that the document covers. Words the KB has never seen count against the score, so off-topic questions score low.
  - Hinglish synonyms (*khali pet → fasting*, *kahan → where*, *paani → water*, ...) and light stemming.
  - Multi-intent splitting: the demo Scene 2 sentence cites `KB-PREP-01`, `KB-POL-02` and `KB-POL-03` together.
  - Top score < `0.6` → `status: "NO_APPROVED_SOURCE"`, `chunks: []`. It never guesses.
  - Every query writes a `RAG_QUERY` audit row. The endpoint is not affected by the `hms_timeout` fault.
- **Touched Stage 1 code (DPDP wiring only)**:
  - `escalate_to_staff` now masks reason/summary/entities before storing and writes an `ESCALATION_CREATED` audit row in the same transaction.
  - `hms.common.mask_phone` delegates to the masker.
  - `main.py` registers the RAG router.
  - `config.py` adds `GEMINI_MODEL` and `GATE2_TIMEOUT_S`.
  - `db.py` adds `TRIGGERS`.
  - `conftest.py` has an autouse fixture that blanks API keys so tests stay offline.

## Verification Results
```
$ cd backend && pytest tests/test_stage2_safety_rag.py -v
106 passed in 0.23s
  PII: 8 phone formats, 3 Aadhaar, 3 ABHA, mixed/idempotent/operational-IDs-kept, nested payload,
       audit row masked + UPDATE/DELETE rejected ("append-only"), escalation card masked + audited
  Gate 1: 17 explicit EN/Hinglish/Hindi red flags -> ESCALATE CRITICAL GATE_1, each <15 ms (p99 over 850 calls <15 ms),
          6 human-transfer phrases, transfer+paraphrase upgraded to CRITICAL, 6 injection/probing -> SECURITY_BLOCK
  Gate 2: 8 paraphrased red flags (Gate 1 misses, Gate 2 catches), 3 HIGH-urgency, 10 advice requests -> REFUSE_ADVICE,
          10 routine demo utterances -> ALLOW (incl. Scene 1/2 lines, "saas nahi aa rahi", prep-medicine question),
          scripts follow language & contain no diagnosis/drug names,
          Gemini mocked: raises-never-lowers, temp 0 + strict schema + masked input, 503 -> heuristic fallback
  RAG: 12 approved queries cite the right KB doc (>= threshold, <= 3 chunks), Scene 2 multi-intent cites 3 docs,
       7 unapproved queries -> NO_APPROVED_SOURCE, endpoint audit rows + works during hms_timeout + 422 on empty

$ pytest -q            # whole suite
122 passed in 0.30s

Live (uvicorn :8000): seed reset 5.7 ms; /api/rag/query fasting -> OK 1.0 [KB-PREP-01, KB-PREP-02] 0.2 ms;
"best diet for diabetes?" -> NO_APPROVED_SOURCE 0.0; escalation summary stored "Caller +91-XXXXXX9887 ...";
sqlite UPDATE audit_logs -> "audit_logs is append-only".
```

## Handoff Notes for Stage 3
- **Turn order**:
  1. `decision = await dual_gate.evaluate(user_text)` before anything else.
  2. Log it: `write_audit_log(session_id, "SAFETY_DECISION", "dual_gate", decision.to_dict(), decision.latency_ms)`.
  3. Then branch on the action:
     - `ESCALATE`: call `service.escalate_to_staff(urgency=decision.urgency, reason=decision.reason, summary=..., session_id, patient_id, entities)` and reply with `decision.fixed_script` (no LLM call).
     - `REFUSE_ADVICE` / `SECURITY_BLOCK`: reply with `decision.fixed_script`. Keep the session state; don't escalate.
     - `ALLOW`: go to the LLM tool caller.
- **RAG tool**: `await retrieve_hospital_policy(query)`. On `NO_APPROVED_SOURCE`, refuse and offer human handoff. Cite `chunks[i].doc_id`. Passing the raw whole utterance is fine: clause splitting handles multi-intent.
- **Data probing needs a verification check**: Gate 1 only catches explicit probing ("other patients' records"). Stage 3 must still check that the caller's phone matches the patient before reading records (e.g. "Anita's report" from a non-Anita caller).
- **Low-confidence speech**: the `AUDIO_CLARITY_FALLBACK` / `low_confidence_streak` logic is Stage 3. It is not in dual_gate.
- **Masking**: mask transcripts with `mask_text` before storing or broadcasting them. `escalate_to_staff` masks its own inputs. `whatsapp_messages.body` is the patient's own channel and stays unmasked; mask it when mirroring to the supervisor feed.
- **Language codes**: dual_gate returns lowercase `en|hi|hinglish`, but the seeded `journey_sessions.language_mode` is `HINGLISH`. Normalise this in the state machine.
- **Adding vocabulary**:
  - When a legitimate Hinglish question misses the RAG, add synonyms in `rag/retriever._SYNONYMS`. Don't lower the threshold.
  - When a safety phrase is missed, add it to the Gate 1 lexicon (explicit) or the Gate 2 concept lists (paraphrase). Then add a test case.
