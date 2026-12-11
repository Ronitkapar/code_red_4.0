"""Stage 1 acceptance tests: seed/reset, 9 HMS tools (8 HMS + RAG in Stage 2), admin toggles."""
import asyncio

import config
from db import fetch_all, fetch_one, get_conn
from seed import COUNT_TABLES

EXPECTED_COUNTS = {
    "doctors": 5, "slots": 13, "patients": 4, "appointments": 2, "waitlist": 1,
    "lab_reports": 3, "billing": 4, "journey_sessions": 1, "whatsapp_messages": 1,
    "escalations": 0, "audit_logs": 0, "kb_entries": 12,
}


async def snapshot() -> dict:
    async with get_conn() as conn:
        return {t: await fetch_all(conn, f"SELECT * FROM {t} ORDER BY 1") for t in COUNT_TABLES + ["opd_counters"]}


async def slot(slot_id: str) -> dict:
    async with get_conn() as conn:
        return await fetch_one(conn, "SELECT * FROM slots WHERE id = ?", (slot_id,))


# ----------------------------------------------------------------------------- seed / reset

async def test_seed_reset_is_idempotent_and_restores_state(client):
    r1 = await client.post("/api/admin/seed/reset")
    assert r1.status_code == 200
    assert r1.json()["counts"] == EXPECTED_COUNTS
    assert r1.json()["elapsed_ms"] < 1000
    first = await snapshot()

    # Mutate state, then reset again: must return to the identical dataset.
    await client.post("/api/hms/appointments", json={
        "patient_id": "pat_priya", "doctor_id": "doc_nair", "slot_time": "09:30", "idempotency_key": "k-mut"})
    await client.post("/api/admin/faults", json={"hms_timeout": True})

    r2 = await client.post("/api/admin/seed/reset")
    assert r2.json()["counts"] == EXPECTED_COUNTS
    assert await snapshot() == first
    assert config.FAULTS["hms_timeout"] is False


async def test_seed_matches_spec(client):
    r = await client.get("/api/hms/slots", params={"dept": "Cardiology"})
    doctors = {d["doctor_id"]: d for d in r.json()["doctors"]}
    assert [s["slot_time"][11:] for s in doctors["doc_sharma"]["open_slots"]] == ["09:30", "11:30", "12:00", "16:00"]
    assert [s["slot_time"][11:] for s in doctors["doc_rao"]["open_slots"]] == ["10:30", "11:30"]
    assert (await slot("slot_sharma_1000"))["status"] == "BOOKED"
    assert (await slot("slot_rao_1000"))["status"] == "BOOKED"


# ----------------------------------------------------------------------------- patients

async def test_patient_lookup_statuses(client):
    r = await client.get("/api/hms/patients", params={"phone": "9845011223"})
    assert r.json()["status"] == "FOUND"
    assert r.json()["patients"][0]["id"] == "pat_anita"

    r = await client.get("/api/hms/patients", params={"abha": "91-7789-2211-9044"})
    assert r.json()["patients"][0]["id"] == "pat_vikram"

    r = await client.get("/api/hms/patients", params={"phone": "+919845099887"})
    assert r.json() == {"status": "NOT_FOUND", "patients": []}

    # Family member sharing Anita's phone -> FOUND_MULTIPLE
    r = await client.post("/api/hms/patients", json={"name": "Rahul Kulkarni", "phone": "+919845011223", "age": 24})
    assert r.status_code == 201
    r = await client.get("/api/hms/patients", params={"phone": "+919845011223"})
    assert r.json()["status"] == "FOUND_MULTIPLE"
    assert len(r.json()["patients"]) == 2

    r = await client.get("/api/hms/patients")
    assert r.status_code == 422


async def test_register_patient_dedupes_on_phone_and_name(client):
    body = {"name": "Ramesh Verma", "phone": "+919845099887", "age": 46, "payer_type": "Star Health TPA"}
    r1 = await client.post("/api/hms/patients", json=body)
    assert r1.status_code == 201 and r1.json()["status"] == "CREATED"
    assert r1.json()["patient"]["id"] == "pat_ramesh"
    assert r1.json()["patient"]["mrn"] == "MRN-2026-0105"

    r2 = await client.post("/api/hms/patients", json={**body, "name": "  ramesh   VERMA ", "phone": "98450 99887"})
    assert r2.status_code == 200 and r2.json()["status"] == "EXISTING"
    assert r2.json()["patient"]["id"] == "pat_ramesh"


# ----------------------------------------------------------------------------- booking

async def test_journey1_new_patient_books_and_gets_whatsapp(client):
    reg = await client.post("/api/hms/patients", json={
        "name": "Ramesh Verma", "phone": "+919845099887", "age": 46, "payer_type": "Star Health TPA"})
    pid = reg.json()["patient"]["id"]
    r = await client.post("/api/hms/appointments", json={
        "patient_id": pid, "doctor_id": "doc_sharma", "slot_time": "11:30",
        "reason": "Cardiology consultation", "idempotency_key": "call-1-turn-7"})
    assert r.status_code == 201
    appt = r.json()["appointment"]
    assert appt["opd_token"] == "OPD-C12"
    assert appt["slot_time"] == "2026-12-01T11:30"
    assert (await slot("slot_sharma_1130"))["status"] == "BOOKED"

    async with get_conn() as conn:
        msgs = await fetch_all(conn, "SELECT * FROM whatsapp_messages WHERE patient_id = ?", (pid,))
        sess = await fetch_one(conn, "SELECT * FROM journey_sessions WHERE patient_id = ?", (pid,))
    assert len(msgs) == 1 and "OPD-C12" in msgs[0]["body"] and "2nd Floor" in msgs[0]["body"]
    assert sess["journey_state"] == "BOOKED" and sess["phone_masked"] == "+91-XXXXXX9887"


async def test_concurrent_double_booking_is_prevented(client):
    async def book(pid, key):
        return await client.post("/api/hms/appointments", json={
            "patient_id": pid, "doctor_id": "doc_sharma", "slot_time": "11:30", "idempotency_key": key})

    results = await asyncio.gather(*(book(p, f"k-{p}") for p in ["pat_priya", "pat_vikram", "pat_suresh"]))
    codes = sorted(r.status_code for r in results)
    assert codes == [201, 409, 409]
    assert all(r.json()["error"] == "SLOT_UNAVAILABLE" for r in results if r.status_code == 409)
    async with get_conn() as conn:
        n = await fetch_one(conn, "SELECT COUNT(*) AS n FROM appointments WHERE slot_id = 'slot_sharma_1130'")
    assert n["n"] == 1


async def test_booking_idempotency_key_replays(client):
    body = {"patient_id": "pat_priya", "doctor_id": "doc_nair", "slot_time": "10:30", "idempotency_key": "same-key"}
    r1 = await client.post("/api/hms/appointments", json=body)
    r2 = await client.post("/api/hms/appointments", json=body)
    assert r1.status_code == 201 and r2.status_code == 200
    assert r2.json()["idempotent_replay"] is True
    assert r1.json()["appointment"]["id"] == r2.json()["appointment"]["id"]
    async with get_conn() as conn:
        n = await fetch_one(conn, "SELECT COUNT(*) AS n FROM appointments WHERE idempotency_key = 'same-key'")
    assert n["n"] == 1


async def test_booking_already_booked_slot_returns_409(client):
    r = await client.post("/api/hms/appointments", json={
        "patient_id": "pat_priya", "doctor_id": "doc_sharma", "slot_time": "10:00"})
    assert r.status_code == 409 and r.json()["error"] == "SLOT_UNAVAILABLE"


# ----------------------------------------------------------------------------- reschedule + backfill

async def test_reschedule_triggers_waitlist_backfill_anita_to_priya(client):
    r = await client.patch("/api/hms/appointments/appt_anita_01", json={"new_slot_time": "16:00"})
    assert r.status_code == 200
    data = r.json()
    assert data["appointment"]["slot_time"] == "2026-12-01T16:00"
    assert data["appointment"]["opd_token"] == "OPD-C10"
    assert data["previous_slot"]["slot_id"] == "slot_sharma_1000"

    bf = data["waitlist_backfill"]
    assert bf["patient_id"] == "pat_priya" and bf["slot_id"] == "slot_sharma_1000"

    assert (await slot("slot_sharma_1600"))["status"] == "BOOKED"
    assert (await slot("slot_sharma_1000"))["status"] == "HELD"
    async with get_conn() as conn:
        wl = await fetch_one(conn, "SELECT * FROM waitlist WHERE id = 'wl_priya_01'")
        offer = await fetch_all(conn, "SELECT * FROM whatsapp_messages WHERE patient_id = 'pat_priya'")
    assert wl["status"] == "OFFERED" and wl["offered_slot_id"] == "slot_sharma_1000"
    assert len(offer) == 1 and "10:00 AM" in offer[0]["body"] and "accept_offer" in offer[0]["action_buttons_json"]

    # Held slot: only Priya can take it.
    r = await client.post("/api/hms/appointments", json={"patient_id": "pat_vikram", "slot_id": "slot_sharma_1000"})
    assert r.status_code == 409
    r = await client.post("/api/hms/appointments", json={"patient_id": "pat_priya", "slot_id": "slot_sharma_1000"})
    assert r.status_code == 201
    async with get_conn() as conn:
        wl = await fetch_one(conn, "SELECT status FROM waitlist WHERE id = 'wl_priya_01'")
    assert wl["status"] == "BOOKED"


async def test_reschedule_into_taken_slot_rolls_back(client):
    r = await client.patch("/api/hms/appointments/appt_suresh_01",
                           json={"new_doctor_id": "doc_sharma", "new_slot_time": "10:00"})
    assert r.status_code == 409
    assert (await slot("slot_rao_1000"))["status"] == "BOOKED"
    async with get_conn() as conn:
        a = await fetch_one(conn, "SELECT slot_id FROM appointments WHERE id = 'appt_suresh_01'")
    assert a["slot_id"] == "slot_rao_1000"


# ----------------------------------------------------------------------------- queue, records, escalation

async def test_queue_status_includes_delay(client):
    await client.post("/api/hms/appointments", json={
        "patient_id": "pat_vikram", "doctor_id": "doc_rao", "slot_time": "11:30"})
    appt = (await client.get("/api/hms/patients", params={"phone": "9845044556"})).json()
    assert appt["status"] == "FOUND"
    await client.post("/api/admin/faults", json={"doctor_delay": {"doctor_id": "doc_rao", "delay_mins": 30}})
    async with get_conn() as conn:
        row = await fetch_one(conn, "SELECT id FROM appointments WHERE patient_id = 'pat_vikram'")
    q = (await client.get("/api/hms/queue", params={"appointment_id": row["id"]})).json()
    assert q["patients_ahead"] == 1
    assert q["doctor_delay_mins"] == 30
    assert q["estimated_wait_mins"] == 40
    assert q["expected_start"] == "2026-12-01T12:00"


async def test_records_returns_billing_and_unclaimed_labs(client):
    r = (await client.get("/api/hms/records/pat_vikram")).json()
    assert {l["test_name"] for l in r["lab_reports"]} == {"HbA1c", "Thyroid Profile (TSH/T3/T4)"}
    assert all(l["status"] == "READY" and l["follow_up_booked"] is False for l in r["lab_reports"])
    assert r["total_balance_inr"] == 650
    assert (await client.get("/api/hms/records/pat_nobody")).status_code == 404


async def test_escalation_locks_session_even_during_hms_timeout(client):
    await client.post("/api/admin/faults", json={"hms_timeout": True})
    r = await client.post("/api/hms/escalations", json={
        "session_id": "sess_call_3", "urgency": "CRITICAL", "reason": "RED_FLAG_CHEST",
        "summary": "Caller reports father has chest heaviness and sweating.",
        "entities": {"relation": "father", "symptoms": ["chest heaviness", "sweating"]}})
    assert r.status_code == 201
    assert r.json()["escalation"]["urgency"] == "CRITICAL"
    async with get_conn() as conn:
        s = await fetch_one(conn, "SELECT * FROM journey_sessions WHERE session_id = 'sess_call_3'")
    assert s["journey_state"] == "ESCALATED" and s["escalation_status"] == "OPEN"


# ----------------------------------------------------------------------------- faults & follow-ups

async def test_hms_timeout_fault_returns_503(client):
    r = await client.post("/api/admin/faults", json={"hms_timeout": True})
    assert r.json()["faults"]["hms_timeout"] is True

    for method, url in [("GET", "/api/hms/slots?dept=Cardiology"), ("GET", "/api/hms/patients?phone=9845011223"),
                        ("GET", "/api/hms/records/pat_anita")]:
        resp = await client.request(method, url)
        assert resp.status_code == 503
        assert resp.json()["error"] == "HMS_TIMEOUT"
    resp = await client.post("/api/hms/appointments", json={"patient_id": "pat_priya", "slot_id": "slot_nair_0930"})
    assert resp.status_code == 503
    assert (await slot("slot_nair_0930"))["status"] == "OPEN"

    await client.post("/api/admin/faults", json={"hms_timeout": False})
    assert (await client.get("/api/hms/slots", params={"dept": "Cardiology"})).status_code == 200


async def test_doctor_delay_returns_alternates_and_notifies_suresh(client):
    r = await client.post("/api/admin/faults", json={"doctor_delay": {"doctor_id": "doc_rao", "delay_mins": 30}})
    assert r.json()["faults"]["doctor_delays"] == [{"doctor_id": "doc_rao", "delay_mins": 30}]
    affected = r.json()["affected_patients"]
    assert [a["patient_id"] for a in affected] == ["pat_suresh"]
    assert affected[0]["expected_start"] == "2026-12-01T10:30"

    s = (await client.get("/api/hms/slots", params={"doctor_id": "doc_rao"})).json()
    assert s["doctors"][0]["delay_mins"] == 30
    assert s["alternates"][0]["doctor_id"] == "doc_sharma"
    assert len(s["alternates"][0]["open_slots"]) == 4

    await client.post("/api/admin/faults", json={"doctor_delay": {"doctor_id": "doc_rao", "delay_mins": 0}})
    s = (await client.get("/api/hms/slots", params={"doctor_id": "doc_rao"})).json()
    assert s["alternates"] == []


async def test_followup_trigger_for_vikram_unclaimed_labs(client):
    r = await client.post("/api/admin/followups/trigger",
                          json={"type": "UNCLAIMED_LAB_REPORT", "patient_id": "pat_vikram"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "SENT"
    assert "HbA1c" in body["body"] and "Thyroid" in body["body"]
    assert sorted(body["lab_report_ids"]) == ["lab_vikram_hba1c", "lab_vikram_thyroid"]

    r = await client.post("/api/admin/followups/trigger", json={"type": "NO_SHOW", "patient_id": "pat_vikram"})
    assert r.status_code == 409
