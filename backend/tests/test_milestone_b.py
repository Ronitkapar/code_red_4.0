"""Milestone B (Live Voice Truth, Shared-Phone Guard & Admin Revenue Wedge) tests."""
from __future__ import annotations

import asyncio
import base64
import json

import httpx
import pytest

import config
from agent import state_machine as sm
from agent.orchestrator import handle_turn
from agent.tools import ToolRunner
from db import fetch_all, fetch_one, get_conn
from safety import dual_gate
from tests.test_stage3_orchestrator import gemini_spy  # noqa: F401
from tests.test_stage4_voice_ws import WS, sarvam, voice, wav_bytes  # noqa: F401
from voice.supervisor import hub

ANITA = "+919845011223"
SURESH = "+919845022334"
VIKRAM = "+919845044556"
RAMESH = "+919845099887"


@pytest.fixture
async def api(client):
    hub.reset()
    yield client
    hub.reset()


async def q1(sql: str, params: tuple = ()) -> dict | None:
    async with get_conn() as c:
        return await fetch_one(c, sql, params)


async def qall(sql: str, params: tuple = ()) -> list[dict]:
    async with get_conn() as c:
        return await fetch_all(c, sql, params)


# --------------------------------------------------------------------------- 1. Sarvam STT capability & audio capture


async def test_health_and_ws_ready_report_sarvam_stt_enabled(api, monkeypatch):
    r_off = await api.get("/health")
    assert r_off.status_code == 200
    assert r_off.json()["sarvam_stt_enabled"] is False
    assert r_off.json()["providers"] == {"stt": "browser", "tts": "browser"}

    from main import app as fastapi_app

    ws_off = await WS(fastapi_app, "/ws/voice/cap_off").connect()
    ready_off = await ws_off.recv()
    assert ready_off["sarvam_stt_enabled"] is False
    await ws_off.close()

    monkeypatch.setattr(config, "SARVAM_API_KEY", "sarvam-test-cap")
    r_on = await api.get("/health")
    assert r_on.status_code == 200
    assert r_on.json()["sarvam_stt_enabled"] is True
    assert r_on.json()["providers"] == {"stt": "sarvam", "tts": "sarvam"}

    ws_on = await WS(fastapi_app, "/ws/voice/cap_on").connect()
    ready_on = await ws_on.recv()
    assert ready_on["sarvam_stt_enabled"] is True
    assert ready_on["providers"] == {"stt": "sarvam", "tts": "sarvam"}
    await ws_on.close()


async def test_ws_audio_chunk_and_end_runs_sarvam_and_broadcasts_latency(api, sarvam):
    from main import app as fastapi_app

    sarvam["stt_text"] = "Mera token kya hai?"
    ws = await voice(fastapi_app, "sarvam_cap_1", ANITA)
    await ws.send({"type": "audio_chunk", "data": base64.b64encode(wav_bytes(500)).decode(), "mime": "audio/webm"})
    await ws.send({"type": "audio_end"})
    tr, _ = await ws.until("transcript")
    assert tr["text"] == "Mera token kya hai?"
    assert tr["provider"] == "sarvam"
    _, frames = await ws.until("tts_end")
    lat = next(f for f in frames if f["type"] == "latency")
    assert lat["stt_ms"] > 0 and lat["stt_provider"] == "sarvam"
    sup_lat = [e for e in hub.recent if e["type"] == "LATENCY_METRIC"]
    assert sup_lat and sup_lat[-1]["data"]["stt_ms"] > 0
    await ws.close()


# --------------------------------------------------------------------------- 2. Parallel Gate 2 veto & distress/confusion


@pytest.mark.parametrize("gate2_payload,expected_action,expected_guard_or_state", [
    ({"urgency": "HIGH", "is_medical_advice_request": False, "reason": "SEMANTIC_URGENT_PAIN"}, "ESCALATE", "ESCALATED"),
    ({"urgency": "NONE", "is_medical_advice_request": True, "reason": "ADVICE_PARAPHRASE"}, "REFUSE_ADVICE", "BOOKED"),
])
async def test_parallel_gate2_veto_discards_speculative_llm_reply(
    api, monkeypatch, gate2_payload, expected_action, expected_guard_or_state
):
    real_client = httpx.AsyncClient
    llm_calls = []

    async def slow_gate2(_text: str):
        await asyncio.sleep(0.05)
        return gate2_payload

    def llm_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        llm_calls.append(body)
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
            {"text": "Speculative unsafe reply that must never reach caller."}
        ]}}]})

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(dual_gate, "gemini_classify", slow_gate2)
    monkeypatch.setattr(httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(llm_handler), **kw))

    r = await handle_turn("g2_veto_1", "Kal appointment chahiye, Doctor se milna hai", caller_phone=ANITA)
    assert r["safety_decision"]["action"] == expected_action
    assert r["journey_state"] == expected_guard_or_state
    assert "Speculative unsafe reply" not in r["reply_text"]
    assert r["tool_calls"] == []
    assert await qall("SELECT 1 FROM audit_logs WHERE event_type = 'TOOL_CALL'") == []


async def test_parallel_gate2_allow_runs_concurrently_with_llm(api, monkeypatch):
    real_client = httpx.AsyncClient

    async def delayed_gate2(_text: str):
        await asyncio.sleep(0.08)
        return {"urgency": "NONE", "is_medical_advice_request": False, "reason": "ok"}

    async def delayed_send(self, request, *args, **kwargs):
        await asyncio.sleep(0.08)
        return httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [
            {"text": "Aapka appointment kal 10:00 AM hai."}
        ]}}]})

    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(dual_gate, "gemini_classify", delayed_gate2)
    monkeypatch.setattr(httpx.AsyncClient, "send", delayed_send)

    r = await handle_turn("g2_conc_1", "Hello", caller_phone=ANITA)
    lat = r["latency_breakdown_ms"]
    assert r["safety_decision"]["action"] == "ALLOW"
    assert lat["gate2_ms"] >= 70
    assert lat["llm_tool_ms"] >= 70
    # Concurrent execution: total wall-clock is much less than serial sum (~160 ms).
    assert lat["total_ms"] < lat["gate2_ms"] + lat["llm_tool_ms"] - 30


@pytest.mark.parametrize("text", [
    "I'm panicking and can't stop crying right now",
    "Mujhe bahut darr lag raha hai aur ghabrahat ho rahi hai",
    "मुझे बहुत डर लग रहा है और घबराहट हो रही है",
])
async def test_caller_distress_triggers_high_escalation(api, text):
    r = await handle_turn("distress_1", text, caller_phone=ANITA)
    assert r["journey_state"] == "ESCALATED"
    assert r["escalation"]["urgency"] == "HIGH"
    assert r["escalation"]["reason"] == "CALLER_DISTRESS"


async def test_repeated_confusion_two_turns_escalates_high(api):
    r1 = await handle_turn("conf_1", "I don't understand what you mean", caller_phone=ANITA)
    assert r1["journey_state"] != "ESCALATED"
    assert r1["escalation"] is None

    r2 = await handle_turn("conf_1", "Still confused, kuch samajh nahi aa raha", caller_phone=ANITA)
    assert r2["journey_state"] == "ESCALATED"
    assert r2["escalation"]["urgency"] == "HIGH"
    assert r2["escalation"]["reason"] == "REPEATED_CONFUSION"


# --------------------------------------------------------------------------- 3. Shared-phone PHI guard


@pytest.mark.parametrize("text", [
    "What is my billing balance?",
    "Mera bill kitna baaki hai?",
    "मेरा बिल कितना बाकी है?",
])
async def test_phi_guard_blocks_unverified_returning_caller(api, text):
    r = await handle_turn("phi_block_1", text, caller_phone=SURESH)
    assert r["guard"] == "PHI_VERIFICATION_REQUIRED"
    assert r["tool_calls"] == []
    assert "900" not in r["reply_text"]
    assert r["session"]["phi_verified"] is False


async def test_phi_guard_auto_verifies_when_name_or_age_matches_same_turn(api):
    r = await handle_turn("phi_auto_name", "Hi, I'm Vikram Singh — is my HbA1c report ready?", caller_phone=VIKRAM)
    assert r["session"]["phi_verified"] is True
    assert ("get_billing_and_report_status", "OK") in [(c["tool"], c["status"]) for c in r["tool_calls"]]
    assert "HbA1c" in r["reply_text"]
    assert await q1("SELECT 1 FROM audit_logs WHERE session_id = 'phi_auto_name' AND event_type = 'PHI_IDENTITY_VERIFIED'")

    r2 = await handle_turn("phi_auto_age", "My age is 61, what is my bill balance?", caller_phone=SURESH)
    assert r2["session"]["phi_verified"] is True
    assert "900" in r2["reply_text"]


async def test_phi_guard_verifies_on_second_turn_by_name_and_by_age(api):
    r1 = await handle_turn("phi_2turn_name", "Mera bill kitna baaki hai?", caller_phone=SURESH)
    assert r1["guard"] == "PHI_VERIFICATION_REQUIRED" and r1["tool_calls"] == []

    r2 = await handle_turn("phi_2turn_name", "Suresh Gowda", caller_phone=SURESH)
    assert r2["session"]["phi_verified"] is True
    assert ("get_billing_and_report_status", "OK") in [(c["tool"], c["status"]) for c in r2["tool_calls"]]
    assert "900" in r2["reply_text"]
    assert await q1("SELECT 1 FROM audit_logs WHERE session_id = 'phi_2turn_name' AND event_type = 'PHI_IDENTITY_VERIFIED'")

    r3 = await handle_turn("phi_2turn_age", "Is my HbA1c report ready?", caller_phone=VIKRAM)
    assert r3["guard"] == "PHI_VERIFICATION_REQUIRED" and r3["tool_calls"] == []

    r4 = await handle_turn("phi_2turn_age", "47", caller_phone=VIKRAM)
    assert r4["session"]["phi_verified"] is True
    assert "HbA1c" in r4["reply_text"]


async def test_phi_guard_refuses_and_audits_on_mismatch(api):
    r1 = await handle_turn("phi_bad", "What is my billing balance?", caller_phone=VIKRAM)
    assert r1["guard"] == "PHI_VERIFICATION_REQUIRED"

    r2 = await handle_turn("phi_bad", "Rohan Kumar, age 29", caller_phone=VIKRAM)
    assert r2["guard"] == "PHI_IDENTITY_MISMATCH"
    assert r2["session"]["phi_verified"] is False
    assert r2["tool_calls"] == []
    assert "650" not in r2["reply_text"] and "HbA1c" not in r2["reply_text"]
    assert await q1("SELECT 1 FROM audit_logs WHERE session_id = 'phi_bad' AND event_type = 'PHI_IDENTITY_MISMATCH'")


async def test_phi_guard_enforced_in_gemini_mode_and_tool_runner(api, gemini_spy):
    gemini_spy["script"].append({"call": {"name": "get_billing_and_report_status", "args": {}}})
    r = await handle_turn("phi_gem", "What is my bill balance?", caller_phone=SURESH)
    assert r["guard"] == "PHI_VERIFICATION_REQUIRED"
    assert r["tool_calls"] == []
    assert gemini_spy["tool_calls"]() == []

    s, _ = await sm.resolve_session("phi_runner", SURESH)
    assert s.phi_verified is False
    rec = await ToolRunner(s).call("get_billing_and_report_status", {})
    assert rec["status"] == "REJECTED" and rec["error"]["code"] == "PHI_NOT_VERIFIED"


async def test_new_patient_registration_sets_phi_verified(api):
    await handle_turn("phi_reg", "Dr. Sharma ke saath appointment chahiye", caller_phone=RAMESH)
    r2 = await handle_turn("phi_reg", "Mera naam Ramesh Verma hai, umar 46, Star Health TPA", caller_phone=RAMESH)
    assert r2["session"]["phi_verified"] is True


# --------------------------------------------------------------------------- 4. Admin KPIs & No-Show Recovery


async def test_admin_kpis_and_no_show_recovery_end_to_end(api):
    k0 = (await api.get("/api/admin/kpis")).json()
    assert k0["total_calls"] == 1
    assert k0["ai_containment_pct"] == 100.0
    assert k0["slots_recovered"] == 0
    assert k0["no_shows_pending"] == 1
    assert k0["no_shows_recovered"] == 0
    assert k0["revenue_protected_inr"] == 0

    snap0 = (await api.get("/api/admin/opd")).json()
    assert len(snap0["no_shows"]) == 1
    assert snap0["no_shows"][0]["id"] == "appt_priya_noshow_01"
    assert snap0["no_shows"][0]["recovery_sent_at"] is None

    # 1. Cancellation backfill offers freed Cardiology slot to Priya -> +1 slot, +₹800
    await handle_turn("kpi_cancel", "Mera appointment cancel kar do", caller_phone=ANITA)
    k1 = (await api.get("/api/admin/kpis")).json()
    assert k1["waitlist_recovered"] == 1
    assert k1["slots_recovered"] == 1
    assert k1["revenue_protected_inr"] == 800

    # 2. Recover seeded NO_SHOW appointment -> +1 no_show_recovered, +₹800 (total ₹1600)
    rec = await api.post("/api/admin/no-shows/appt_priya_noshow_01/recover")
    assert rec.status_code == 200
    rdata = rec.json()
    assert rdata["status"] == "SENT" and rdata["patient_id"] == "pat_priya"
    assert rdata["estimated_fee_inr"] == 800

    k2 = (await api.get("/api/admin/kpis")).json()
    assert k2["no_shows_pending"] == 0
    assert k2["no_shows_recovered"] == 1
    assert k2["slots_recovered"] == 2
    assert k2["revenue_protected_inr"] == 1600

    # WhatsApp thread + OPD snapshot + audit + WS broadcasts updated
    msgs = (await api.get("/api/whatsapp/messages", params={"patient_id": "pat_priya"})).json()["messages"]
    assert any("missed you" in m["body"].lower() for m in msgs)
    snap1 = (await api.get("/api/admin/opd")).json()
    assert snap1["no_shows"][0]["recovery_sent_at"] is not None
    assert await q1("SELECT 1 FROM audit_logs WHERE event_type = 'NO_SHOW_RECOVERY_SENT'")
    assert any(e["type"] == "WHATSAPP_SYNC" and e["data"].get("kind") == "NO_SHOW_RECOVERY" for e in hub.recent)
    assert any(e["type"] == "OPD_UPDATE" and e["data"].get("reason") == "NO_SHOW_RECOVERY_SENT" for e in hub.recent)

    # Non-NO_SHOW appointment returns 409
    bad = await api.post("/api/admin/no-shows/appt_suresh_01/recover")
    assert bad.status_code == 409 and bad.json()["error"] == "APPOINTMENT_NOT_NO_SHOW"


async def test_hybrid_fast_path_runs_deterministic_first_and_gemini_on_novel_queries(api, monkeypatch, gemini_spy):
    monkeypatch.setattr(config, "HYBRID_FAST_PATH", True)
    gemini_spy["script"].append({"text": "Aap Gate 1 se wheelchair le sakte hain."})

    # 1. Structured query runs deterministically without invoking Gemini LLM tool caller.
    r1 = await handle_turn("hyb_1", "Dr. Sharma ke saath kal ka slot available hai?", caller_phone=SURESH)
    assert r1["engine"] == "deterministic"
    assert ("check_availability", "OK") in [(c["tool"], c["status"]) for c in r1["tool_calls"]]
    assert gemini_spy["tool_calls"]() == []

    # 2. Unmatched conversational query falls through cleanly to Gemini.
    r2 = await handle_turn("hyb_2", "Thank you so much, appreciate your help today", caller_phone=ANITA)
    assert r2["engine"] == "gemini"
    assert "wheelchair" in r2["reply_text"].lower()
    assert len(gemini_spy["tool_calls"]()) == 1
