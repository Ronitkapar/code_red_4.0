"""Stage 5: backend endpoints and broadcasts the 3-pane workspace relies on.

The UI holds no demo data: caller presets, OPD snapshot, WhatsApp threads and the nurse takeover
all come from these routes, and admin actions are published to the supervisor feed.
"""
from __future__ import annotations

import json

import pytest

import config
from agent.replies import say
from db import fetch_all, fetch_one, get_conn
from voice.supervisor import EVENT_TYPES, hub

RAMESH = "+919845099887"
ANITA = "+919845011223"
URGENT = "+919845077777"
SCENE1 = [
    "Hello? Haan ji, mujhe na kal subah Dr. Sharma ke paas cardiology ka appointment chahiye tha.",
    "Achha ji, mera naam Ramesh Verma hai, umar 46 saal, aur insurance mein Star Health TPA hai.",
    "Arre rukiye, 9:30 nahi ho payega — 11:30 ke baad koi slot hai kya?",
    "Haan, perfect! 11:30 book kar dijiye please.",
]
SCENE2 = ("Hi, main Anita bol rahi hoon — mujhe kal 10 baje wala appointment 4 baje shift karna hai, "
          "aur haan, lipid test ke liye fasting zaroori hai kya? Mera report ready hai?")
SCENE3 = ("Hello?! Please jaldi doctor se baat karwaiye — mere papa ke seene mein bahut bharipan lag raha hai "
          "aur unhe paseena bhi aa raha hai!")
RAW_DIGITS = ("9845099887", "9845011223", "9845022334", "9845033445", "9845044556", "9845077777")


@pytest.fixture
async def api(client):
    hub.reset()
    config.FAULTS["hms_timeout"] = False
    yield client
    config.FAULTS["hms_timeout"] = False
    hub.reset()


async def chat(api, sid: str, text: str, phone: str) -> dict:
    r = await api.post("/api/chat/turn", json={"session_id": sid, "text": text, "caller_phone": phone})
    assert r.status_code == 200, r.text
    return r.json()


def no_raw_phone(obj) -> None:
    blob = json.dumps(obj, ensure_ascii=False)
    for d in RAW_DIGITS:
        assert d not in blob, f"raw phone {d} leaked"


def events(kind: str) -> list[dict]:
    return [e for e in hub.recent if e["type"] == kind]


async def q1(sql: str, params: tuple = ()) -> dict | None:
    async with get_conn() as c:
        return await fetch_one(c, sql, params)


# --------------------------------------------------------------------------- demo script

async def test_demo_script_profiles(api):
    r = await api.get("/api/admin/demo/script")
    assert r.status_code == 200
    profiles = {p["id"]: p for p in r.json()["profiles"]}
    assert set(profiles) == {"new_ramesh", "returning_anita", "urgent_demo", "fault_suresh"}
    assert profiles["new_ramesh"]["label"] == "New Caller: Ramesh"
    assert [u["text"] for u in profiles["new_ramesh"]["utterances"]] == SCENE1
    assert profiles["returning_anita"]["utterances"][0]["text"] == SCENE2
    assert profiles["urgent_demo"]["utterances"][0]["text"] == SCENE3
    assert profiles["new_ramesh"]["phone_masked"] == "+91-XXXXXX9887"
    # Ramesh and the urgent caller must be unknown to the seed (they demo the NEW path).
    for pid in ("new_ramesh", "urgent_demo"):
        assert await q1("SELECT id FROM patients WHERE phone = ?", (profiles[pid]["phone"],)) is None
    assert await q1("SELECT id FROM patients WHERE phone = ?", (profiles["returning_anita"]["phone"],))


# --------------------------------------------------------------------------- OPD snapshot

async def test_opd_snapshot_seeded_and_masked(api):
    r = await api.get("/api/admin/opd")
    assert r.status_code == 200
    snap = r.json()
    no_raw_phone(snap)
    assert snap["faults"] == {"hms_timeout": False}
    assert [d["id"] for d in snap["doctors"]] == ["doc_iyer", "doc_nair", "doc_patel", "doc_rao", "doc_sharma"]
    assert [(w["patient_name"], w["status"]) for w in snap["waitlist"]] == [("Priya Menon", "WAITING")]
    assert {(x["patient_id"], x["test_name"]) for x in snap["unclaimed_reports"]} == {
        ("pat_anita", "Fasting Lipid Profile"), ("pat_vikram", "HbA1c"), ("pat_vikram", "Thyroid Profile (TSH/T3/T4)")}
    assert snap["escalations"] == []
    assert {p["id"] for p in snap["patients"]} == {"pat_anita", "pat_suresh", "pat_priya", "pat_vikram"}
    assert all(p["phone_masked"].startswith("+91-XXXXXX") for p in snap["patients"])
    assert snap["sessions"][0]["session_id"] == "sess_anita_prev"


async def test_opd_snapshot_shows_backfill_after_scene2(api):
    await chat(api, "ui_s2", SCENE2, ANITA)
    snap = (await api.get("/api/admin/opd")).json()
    (w,) = snap["waitlist"]
    assert w["status"] == "OFFERED" and w["offered_slot_time"] == f"{config.SEED_DATE}T10:00"
    assert events("WAITLIST_BACKFILL")[0]["data"]["patient_id"] == "pat_priya"


async def test_console_views_work_during_hms_timeout(api):
    r = await api.post("/api/admin/faults", json={"hms_timeout": True})
    assert r.json()["faults"]["hms_timeout"] is True
    assert (await api.get("/api/admin/opd")).json()["faults"]["hms_timeout"] is True
    assert (await api.get("/api/whatsapp/messages", params={"patient_id": "pat_anita"})).status_code == 200
    assert (await api.get("/api/admin/demo/script")).status_code == 200


# --------------------------------------------------------------------------- WhatsApp thread

async def test_whatsapp_messages_seeded_thread(api):
    r = await api.get("/api/whatsapp/messages", params={"patient_id": "pat_anita"})
    assert r.status_code == 200
    body = r.json()
    no_raw_phone(body)
    assert body["patient"]["name"] == "Anita Kulkarni" and body["patient"]["phone_masked"] == "+91-XXXXXX1223"
    assert any("OPD-C10" in m["body"] for m in body["messages"])
    assert all(isinstance(m["action_buttons"], list) for m in body["messages"])
    assert (await api.get("/api/whatsapp/messages", params={"patient_id": "pat_nobody"})).status_code == 404


async def test_whatsapp_thread_after_voice_booking_is_ordered(api):
    sid = "ui_s1"
    for line in SCENE1:
        sid = (await chat(api, sid, line, RAMESH))["session_id"]
    msgs = (await api.get("/api/whatsapp/messages", params={"patient_id": "pat_ramesh"})).json()["messages"]
    assert any("OPD-C12" in m["body"] for m in msgs)
    ids = [b["id"] for m in msgs for b in m["action_buttons"]]
    assert "confirm" in ids and "reschedule" in ids
    await api.post("/api/whatsapp/action", json={"action": "CONFIRM_VISIT", "patient_id": "pat_ramesh"})
    msgs2 = (await api.get("/api/whatsapp/messages", params={"patient_id": "pat_ramesh"})).json()["messages"]
    assert msgs2[: len(msgs)] == msgs  # oldest -> newest, new ones appended
    assert [m["sender"] for m in msgs2[len(msgs):]] == ["PATIENT", "HOSPITAL"]


# --------------------------------------------------------------------------- takeover

async def test_takeover_flow(api):
    r = await chat(api, "ui_s3", SCENE3, URGENT)
    assert r["journey_state"] == "ESCALATED"
    snap = (await api.get("/api/admin/opd")).json()
    esc = snap["escalations"][0]
    assert esc["urgency"] == "CRITICAL" and esc["status"] == "OPEN" and esc["session_id"] == "ui_s3"

    t = await api.post(f"/api/admin/escalations/{esc['id']}/takeover", json={"staff": "nurse_kavya"})
    assert t.status_code == 200
    assert t.json()["escalation"]["status"] == "TAKEN_OVER"
    sess = (await api.get("/api/sessions/ui_s3")).json()["session"]
    assert sess["escalation_status"] == "TAKEN_OVER" and sess["journey_state"] == "ESCALATED"
    audit = await q1("SELECT * FROM audit_logs WHERE event_type = 'ESCALATION_TAKEN_OVER'")
    assert audit["session_id"] == "ui_s3" and audit["actor"] == "nurse_kavya"
    (ev,) = events("ESCALATION_UPDATE")
    assert ev["session_id"] == "ui_s3" and ev["data"]["status"] == "TAKEN_OVER"

    again = await api.post(f"/api/admin/escalations/{esc['id']}/takeover")
    assert again.status_code == 409 and again.json()["error"] == "ESCALATION_NOT_OPEN"
    assert (await api.post("/api/admin/escalations/esc_nope/takeover")).status_code == 404

    # The AI stays on the hold script once a nurse owns the call: no tools, no booking talk.
    r2 = await chat(api, "ui_s3", "Kal ka appointment book karna hai", URGENT)
    assert r2["tool_calls"] == [] and r2["reply_text"] == say("ESCALATED_HOLD", r2["language"])


# --------------------------------------------------------------------------- admin broadcasts

async def test_reset_clears_replay_and_broadcasts(api):
    await chat(api, "ui_r", SCENE1[0], RAMESH)
    assert len(hub.recent) > 1
    r = await api.post("/api/admin/seed/reset")
    assert r.json()["status"] == "RESET_OK"
    assert [e["type"] for e in hub.recent] == ["DEMO_RESET"]
    assert hub.recent[0]["data"]["counts"]["patients"] == 4


async def test_reset_hangs_up_live_calls_without_committing(api):
    from main import app as fastapi_app
    from tests.test_stage4_voice_ws import Closed, voice

    ws = await voice(fastapi_app, "ui_live_call", RAMESH)
    await ws.send({"type": "final_transcript", "text": SCENE1[0]})
    await ws.until("agent_reply")  # reply is pending (never acknowledged)
    r = await api.post("/api/admin/seed/reset")
    assert r.status_code == 200
    frames = []
    with pytest.raises(Closed):
        while True:
            frames.append(await ws.recv(2))
    assert any(f["type"] == "call_ended" and f.get("reason") == "demo_reset" for f in frames)
    assert ws.close_code == 4000
    await ws.close()  # client acknowledges the server close; run() then exits via hang-up (nothing pending)
    async with get_conn() as c:
        assert await fetch_all(c, "SELECT * FROM conversation_turns") == []
        assert await fetch_one(c, "SELECT * FROM journey_sessions WHERE session_id = 'ui_live_call'") is None
    assert [e["type"] for e in hub.recent] == ["DEMO_RESET"]
    assert hub.recent[0]["data"]["calls_ended"] == 1


async def test_doctor_delay_broadcasts(api):
    r = await api.post("/api/admin/faults", json={"doctor_delay": {"doctor_id": "doc_rao", "delay_mins": 30}})
    assert r.status_code == 200
    (opd,) = events("OPD_UPDATE")
    assert opd["data"]["reason"] == "FAULTS_CHANGED"
    assert opd["data"]["faults"]["doctor_delays"] == [{"doctor_id": "doc_rao", "delay_mins": 30}]
    sync = events("WHATSAPP_SYNC")
    assert [e["data"]["patient_id"] for e in sync] == ["pat_suresh"]
    assert sync[0]["data"]["kind"] == "DOCTOR_DELAY_ALERT"
    doc = next(d for d in (await api.get("/api/admin/opd")).json()["doctors"] if d["id"] == "doc_rao")
    assert (doc["delay_mins"], doc["status"]) == (30, "DELAYED")
    await api.post("/api/admin/faults", json={"doctor_delay": {"doctor_id": "doc_rao", "delay_mins": 0}})
    assert len(events("OPD_UPDATE")) == 2 and len(events("WHATSAPP_SYNC")) == 1  # clearing sends no alert


async def test_followup_broadcasts(api):
    r = await api.post("/api/admin/followups/trigger", json={"type": "UNCLAIMED_LAB_REPORT", "patient_id": "pat_vikram"})
    assert r.status_code == 200
    (sync,) = events("WHATSAPP_SYNC")
    assert sync["data"]["patient_id"] == "pat_vikram" and sync["data"]["kind"] == "FOLLOW_UP_UNCLAIMED_LAB_REPORT"
    (st,) = events("STATE_TRANSITION")
    assert st["data"]["to"] == "FOLLOW_UP" and st["session_id"] == sync["session_id"]
    assert events("OPD_UPDATE")[0]["data"]["reason"] == "FOLLOW_UP_SENT"
    snap = (await api.get("/api/admin/opd")).json()
    vik = [x for x in snap["unclaimed_reports"] if x["patient_id"] == "pat_vikram"]
    assert len(vik) == 2 and all(x["follow_up_sent_at"] for x in vik)
    anita = next(x for x in snap["unclaimed_reports"] if x["patient_id"] == "pat_anita")
    assert anita["follow_up_sent_at"] is None
    audit = await q1("SELECT * FROM audit_logs WHERE event_type = 'FOLLOWUP_SENT'")
    assert audit["session_id"] == sync["session_id"]


async def test_new_event_types_registered_and_feed_masked(api):
    assert {"ESCALATION_UPDATE", "OPD_UPDATE", "DEMO_RESET"} <= set(EVENT_TYPES)
    sid = "ui_all"
    for line in SCENE1:
        sid = (await chat(api, sid, line, RAMESH))["session_id"]
    await chat(api, "ui_s3b", SCENE3, URGENT)
    await api.post("/api/admin/faults", json={"doctor_delay": {"doctor_id": "doc_sharma", "delay_mins": 30}})
    await api.post("/api/admin/followups/trigger", json={"type": "UNCLAIMED_LAB_REPORT", "patient_id": "pat_vikram"})
    no_raw_phone(list(hub.recent))
