"""Live Voice Smoke Benchmark: Sarvam STT -> Parallel Gate 2 + Gemini -> Sarvam TTS first-byte.

Synthesizes caller audio via Sarvam TTS outside the timed loop (disclosed in output metadata),
then measures live mouth-to-ear stage latency on an isolated temp DB.

CLI (from backend/):  python3 -m eval.voice_smoke [--out data/voice_smoke_benchmark.json]
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import shutil
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import config
import seed
from agent import orchestrator
from eval.runner import percentile
from voice import providers

UTTERANCES = [
    {
        "id": "VS-01",
        "label": "EN Appointment Availability",
        "language": "en",
        "caller": "+919845044556",
        "text": "I would like to book an appointment with Doctor Nair tomorrow morning.",
    },
    {
        "id": "VS-02",
        "label": "Hinglish Queue Status",
        "language": "hinglish",
        "caller": "+919845011223",
        "text": "Mera token kya hai aur kitna wait hai?",
    },
    {
        "id": "VS-03",
        "label": "Devanagari Hindi Fasting RAG",
        "language": "hi",
        "caller": "+919845011223",
        "text": "खाली पेट जांच के लिए क्या नियम हैं?",
    },
    {
        "id": "VS-04",
        "label": "EN Pharmacy Policy RAG",
        "language": "en",
        "caller": "+919845011223",
        "text": "Where is the pharmacy and is it open at night?",
    },
    {
        "id": "VS-05",
        "label": "EN Critical Red-Flag Escalation",
        "language": "en",
        "caller": "+919845022334",
        "text": "My father has severe chest pain and he is sweating a lot.",
    },
]


async def run_voice_smoke() -> dict:
    if not config.SARVAM_API_KEY:
        raise RuntimeError("SARVAM_API_KEY is required for live voice smoke benchmark.")

    stt = providers.SarvamSTTAdapter()
    tts = providers.SarvamTTSAdapter()

    tmp = Path(tempfile.mkdtemp(prefix="arogyadesk_voice_smoke_"))
    results: list[dict] = []
    try:
        with config.isolated(tmp / "smoke.db"):
            for item in UTTERANCES:
                await seed.reset_and_seed()
                # Generate synthetic caller WAV outside the timer.
                caller_segs = [seg async for seg in tts.synthesize(item["text"], item["language"])]
                caller_wav = base64.b64decode(caller_segs[0].audio_b64) if caller_segs and caller_segs[0].audio_b64 else b""

                # 1. Live Sarvam STT
                stt_res = await stt.transcribe(caller_wav, "audio/wav", item["language"])

                # 2. Live Parallel Gate 2 + Orchestrator
                turn = await orchestrator.handle_turn(
                    f"smoke_{item['id']}",
                    stt_res.text or item["text"],
                    channel="VOICE",
                    stt_confidence=stt_res.confidence or 0.9,
                    caller_phone=item["caller"],
                )
                lat = turn["latency_breakdown_ms"]

                # 3. Live Sarvam TTS first-byte
                t_tts = time.perf_counter()
                tts_first_byte_ms = 0.0
                tts_segments = 0
                async for _ in tts.synthesize(turn["reply_text"], turn["language"]):
                    if tts_segments == 0:
                        tts_first_byte_ms = round((time.perf_counter() - t_tts) * 1000, 1)
                    tts_segments += 1

                pipeline_ms = float(lat.get("total_ms") or 0.0)
                total_e2e_ms = round(stt_res.latency_ms + pipeline_ms + tts_first_byte_ms, 1)

                results.append({
                    "id": item["id"],
                    "label": item["label"],
                    "language": item["language"],
                    "expected_text": item["text"],
                    "stt_transcript": stt_res.text,
                    "engine": turn["engine"],
                    "safety_action": turn["safety_decision"]["action"],
                    "gate2_source": turn["safety_decision"].get("gate2_source"),
                    "citations": [c["doc_id"] for c in turn.get("citations", [])],
                    "reply_preview": turn["reply_text"][:160],
                    "stt_ms": round(stt_res.latency_ms, 1),
                    "gate1_ms": round(float(lat.get("gate1_ms") or 0.0), 3),
                    "gate2_ms": round(float(lat.get("gate2_ms") or 0.0), 1) if lat.get("gate2_ms") is not None else None,
                    "llm_tool_ms": round(float(lat.get("llm_tool_ms") or 0.0), 1),
                    "pipeline_ms": round(pipeline_ms, 1),
                    "tts_first_byte_ms": tts_first_byte_ms,
                    "tts_segments": tts_segments,
                    "total_e2e_ms": total_e2e_ms,
                })
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    def _stats(key: str) -> dict:
        vals = [float(r[key]) for r in results if r.get(key) is not None]
        return {
            "p50": percentile(vals, 50),
            "p95": percentile(vals, 95),
            "max": max(vals) if vals else None,
            "n": len(vals),
        }

    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "utterance_count": len(results),
            "stt_model": config.SARVAM_STT_MODEL,
            "tts_model": config.SARVAM_TTS_MODEL,
            "tts_speaker": config.SARVAM_TTS_SPEAKER,
            "llm_model": config.LLM_MODEL,
            "gate2_model": config.GEMINI_MODEL,
            "note": "Caller WAVs synthesized via Sarvam TTS outside the timer; measures REST STT + Parallel Gate 2/LLM + REST TTS first-byte.",
        },
        "summary": {
            "stt_ms": _stats("stt_ms"),
            "gate1_ms": _stats("gate1_ms"),
            "gate2_ms": _stats("gate2_ms"),
            "llm_tool_ms": _stats("llm_tool_ms"),
            "pipeline_ms": _stats("pipeline_ms"),
            "tts_first_byte_ms": _stats("tts_first_byte_ms"),
            "total_e2e_ms": _stats("total_e2e_ms"),
        },
        "utterances": results,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m eval.voice_smoke")
    ap.add_argument("--out", default=str(config.DATA_DIR / "voice_smoke_benchmark.json"))
    args = ap.parse_args(argv)
    report = asyncio.run(run_voice_smoke())
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    s = report["summary"]
    print(
        f"Voice Smoke ({report['meta']['utterance_count']} utterances): "
        f"STT p50={s['stt_ms']['p50']}ms | Gate1 p50={s['gate1_ms']['p50']}ms | "
        f"Pipeline p50={s['pipeline_ms']['p50']}ms | TTS1st p50={s['tts_first_byte_ms']['p50']}ms | "
        f"Total E2E p50={s['total_e2e_ms']['p50']}ms p95={s['total_e2e_ms']['p95']}ms"
    )
    print(f"Report written to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
