"""Mock HMS tool implementations (FHIR-aligned, atomic, deterministic).

These functions are the agent's tools: Stage 3's orchestrator can call them directly or via
the REST router. Every write runs inside `BEGIN IMMEDIATE` (see db.transaction) so concurrent
callers can never double-book a slot.
"""
from __future__ import annotations

import functools
import json
import re

import config
from db import fetch_all, fetch_one, get_conn, transaction
from safety import pii_masker
from hms.common import (
    DEPT_FLOOR,
    DEPT_PREFIX,
    HMSError,
    add_minutes,
    hhmm,
    in_window,
    mask_phone,
    new_id,
    normalize_phone,
    normalize_slot_time,
    now_iso,
    pretty_date,
    pretty_time,
)

DOCUMENT_CHECKLIST = (
    "Please bring: Govt photo ID (Aadhaar/PAN), ABHA ID (optional), prior prescriptions & reports, "
    "TPA/insurance card. [KB-DOC-01]"
)
AVG_CONSULT_MINS = 10
DEPT_CONSULT_FEE_INR = {
    "Cardiology": 800,
    "Orthopedics": 800,
    "General Medicine": 600,
    "Diagnostics / Pathology": 500,
}
DEFAULT_CONSULT_FEE_INR = 800


def hms_tool(fn):
    """Fault-injection guard: when `hms_timeout` is on, the tool fails like a timed-out HMS."""

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        if config.faults().get("hms_timeout"):
            raise HMSError(503, "HMS_TIMEOUT", "Hospital management system did not respond (simulated timeout).")
        return await fn(*args, **kwargs)

    return wrapper


# --------------------------------------------------------------------------- helpers

def _buttons(*items: tuple[str, str, dict]) -> str:
    return json.dumps([{"id": i, "label": label, "payload": payload} for i, label, payload in items])


async def _insert_whatsapp(conn, patient_id: str, body: str, buttons_json: str = "[]",
                           session_id: str | None = None, sender: str = "HOSPITAL") -> str:
    msg_id = new_id("wa")
    await conn.execute(
        "INSERT INTO whatsapp_messages (id, patient_id, session_id, sender, body, action_buttons_json, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (msg_id, patient_id, session_id, sender, body, buttons_json, now_iso()),
    )
    return msg_id


async def _get_patient(conn, patient_id: str) -> dict:
    patient = await fetch_one(conn, "SELECT * FROM patients WHERE id = ?", (patient_id,))
    if not patient:
        raise HMSError(404, "PATIENT_NOT_FOUND", f"No patient with id '{patient_id}'.")
    return patient


async def _get_doctor(conn, doctor_id: str) -> dict:
    doctor = await fetch_one(conn, "SELECT * FROM doctors WHERE id = ?", (doctor_id,))
    if not doctor:
        raise HMSError(404, "DOCTOR_NOT_FOUND", f"No doctor with id '{doctor_id}'.")
    return doctor


async def _resolve_slot(conn, slot_id: str | None, doctor_id: str | None, slot_time: str | None) -> dict:
    if slot_id:
        slot = await fetch_one(conn, "SELECT * FROM slots WHERE id = ?", (slot_id,))
    elif doctor_id and slot_time:
        slot = await fetch_one(
            conn, "SELECT * FROM slots WHERE doctor_id = ? AND slot_time = ?",
            (doctor_id, normalize_slot_time(slot_time)),
        )
    else:
        raise HMSError(422, "SLOT_REQUIRED", "Provide slot_id, or doctor_id + slot_time.")
    if not slot:
        raise HMSError(404, "SLOT_NOT_FOUND", "That slot does not exist in the schedule.")
    return slot


async def _next_opd_token(conn, department: str) -> str:
    prefix = DEPT_PREFIX.get(department, "X")
    row = await fetch_one(conn, "SELECT next_no FROM opd_counters WHERE dept_prefix = ?", (prefix,))
    if row is None:
        await conn.execute("INSERT INTO opd_counters (dept_prefix, next_no) VALUES (?, 1)", (prefix,))
        n = 1
    else:
        n = row["next_no"]
    await conn.execute("UPDATE opd_counters SET next_no = ? WHERE dept_prefix = ?", (n + 1, prefix))
    return f"OPD-{prefix}{n}"


async def _appointment_view(conn, appointment_id: str) -> dict:
    row = await fetch_one(
        conn,
        """SELECT a.*, s.slot_time, d.name AS doctor_name, d.department, d.room_no, d.delay_mins,
                  p.name AS patient_name
           FROM appointments a
           JOIN slots s ON s.id = a.slot_id
           JOIN doctors d ON d.id = a.doctor_id
           JOIN patients p ON p.id = a.patient_id
           WHERE a.id = ?""",
        (appointment_id,),
    )
    if not row:
        raise HMSError(404, "APPOINTMENT_NOT_FOUND", f"No appointment with id '{appointment_id}'.")
    row["floor"] = DEPT_FLOOR.get(row["department"])
    return row


async def _upsert_session(conn, patient_id: str | None, session_id: str | None, **fields) -> str:
    """Create or update the patient's journey session; returns session_id."""
    if not session_id and patient_id:
        row = await fetch_one(
            conn,
            "SELECT session_id FROM journey_sessions WHERE patient_id = ? ORDER BY updated_at DESC LIMIT 1",
            (patient_id,),
        )
        session_id = row["session_id"] if row else None
    existing = (
        await fetch_one(conn, "SELECT session_id FROM journey_sessions WHERE session_id = ?", (session_id,))
        if session_id else None
    )
    fields["updated_at"] = now_iso()
    if existing:
        if patient_id:
            fields.setdefault("patient_id", patient_id)
        sets = ", ".join(f"{k} = ?" for k in fields)
        await conn.execute(
            f"UPDATE journey_sessions SET {sets} WHERE session_id = ?", (*fields.values(), session_id)
        )
        return session_id

    session_id = session_id or new_id("sess")
    phone_masked = None
    if patient_id:
        p = await fetch_one(conn, "SELECT phone FROM patients WHERE id = ?", (patient_id,))
        phone_masked = mask_phone(p["phone"]) if p else None
    fields = {"session_id": session_id, "patient_id": patient_id, "phone_masked": phone_masked, **fields}
    cols = ", ".join(fields)
    await conn.execute(
        f"INSERT INTO journey_sessions ({cols}) VALUES ({', '.join('?' * len(fields))})", tuple(fields.values())
    )
    return session_id


async def _backfill_freed_slot(conn, slot: dict) -> dict | None:
    """Offer a freed slot to the best-matching waitlisted patient (priority, then FIFO)."""
    doctor = await _get_doctor(conn, slot["doctor_id"])
    candidates = await fetch_all(
        conn,
        """SELECT w.*, p.name AS patient_name FROM waitlist w JOIN patients p ON p.id = w.patient_id
           WHERE w.status = 'WAITING' AND w.department = ?
             AND (w.doctor_id IS NULL OR w.doctor_id = ?)
           ORDER BY w.priority ASC, w.created_at ASC""",
        (doctor["department"], doctor["id"]),
    )
    match = next((w for w in candidates if in_window(slot["slot_time"], w["preferred_window"])), None)
    if not match:
        return None

    await conn.execute("UPDATE slots SET status = 'HELD', appointment_id = NULL WHERE id = ?", (slot["id"],))
    await conn.execute(
        "UPDATE waitlist SET status = 'OFFERED', offered_slot_id = ? WHERE id = ?", (slot["id"], match["id"])
    )
    first_name = match["patient_name"].split()[0]
    body = (
        f"🎉 Good news, {first_name}! A {doctor['department']} slot you were waiting for just opened:\n"
        f"{doctor['name']} · {pretty_date(slot['slot_time'])} · {pretty_time(slot['slot_time'])}\n"
        f"Room {doctor['room_no']}, {DEPT_FLOOR.get(doctor['department'], '')}\n"
        "Tap Accept to book it."
    )
    payload = {"waitlist_id": match["id"], "slot_id": slot["id"]}
    msg_id = await _insert_whatsapp(
        conn, match["patient_id"], body,
        _buttons(("accept_offer", f"Accept {pretty_time(slot['slot_time'])}", payload),
                 ("decline_offer", "Decline", payload)),
    )
    return {
        "waitlist_id": match["id"],
        "patient_id": match["patient_id"],
        "patient_name": match["patient_name"],
        "slot_id": slot["id"],
        "slot_time": slot["slot_time"],
        "doctor_id": doctor["id"],
        "whatsapp_message_id": msg_id,
    }


# --------------------------------------------------------------------------- 1. patient_lookup

@hms_tool
async def patient_lookup(phone: str | None = None, abha: str | None = None) -> dict:
    if not phone and not abha:
        raise HMSError(422, "IDENTIFIER_REQUIRED", "Provide phone or abha.")
    clauses, params = [], []
    if phone:
        clauses.append("phone = ?")
        params.append(normalize_phone(phone))
    if abha:
        clauses.append("REPLACE(abha_id, '-', '') = ?")
        params.append(re.sub(r"\D", "", abha))
    async with get_conn() as conn:
        patients = await fetch_all(
            conn, f"SELECT * FROM patients WHERE {' OR '.join(clauses)} ORDER BY id", tuple(params)
        )
    status = "NOT_FOUND" if not patients else "FOUND" if len(patients) == 1 else "FOUND_MULTIPLE"
    return {"status": status, "patients": patients}


# --------------------------------------------------------------------------- 2. register_patient

def _slug(name: str) -> str:
    first = re.sub(r"[^a-z0-9]", "", (name.split() or ["patient"])[0].lower())
    return first or "patient"


@hms_tool
async def register_patient(name: str, phone: str, age: int | None = None,
                           abha_id: str | None = None, payer_type: str | None = None) -> dict:
    name = " ".join(name.split())
    if not name:
        raise HMSError(422, "NAME_REQUIRED", "Patient name is required.")
    phone = normalize_phone(phone)
    async with get_conn() as conn:
        async with transaction(conn):
            dup = await fetch_one(
                conn, "SELECT * FROM patients WHERE phone = ? AND LOWER(name) = LOWER(?)", (phone, name)
            )
            if dup:
                return {"status": "EXISTING", "patient": dup}

            base = f"pat_{_slug(name)}"
            pid, i = base, 2
            while await fetch_one(conn, "SELECT 1 AS x FROM patients WHERE id = ?", (pid,)):
                pid, i = f"{base}{i}", i + 1
            row = await fetch_one(conn, "SELECT MAX(CAST(SUBSTR(mrn, 10) AS INTEGER)) AS m FROM patients")
            mrn = f"MRN-2026-{(row['m'] or 100) + 1:04d}"
            await conn.execute(
                "INSERT INTO patients (id, mrn, name, age, phone, abha_id, payer_type, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (pid, mrn, name, age, phone, abha_id, payer_type, now_iso()),
            )
            patient = await fetch_one(conn, "SELECT * FROM patients WHERE id = ?", (pid,))
    return {"status": "CREATED", "patient": patient}


# --------------------------------------------------------------------------- 3. check_availability

@hms_tool
async def check_availability(dept: str | None = None, doctor_id: str | None = None,
                             date: str | None = None, after: str | None = None) -> dict:
    date = date or config.SEED_DATE
    clauses, params = [], []
    if dept:
        clauses.append("LOWER(department) = LOWER(?)")
        params.append(dept.strip())
    if doctor_id:
        clauses.append("id = ?")
        params.append(doctor_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    after_ts = normalize_slot_time(after, date) if after else None

    async with get_conn() as conn:
        doctors = await fetch_all(conn, f"SELECT * FROM doctors {where} ORDER BY id", tuple(params))
        if not doctors:
            raise HMSError(404, "NO_MATCHING_DOCTOR", "No doctor matches that department/doctor.")

        async def open_slots(doc: dict) -> list[dict]:
            rows = await fetch_all(
                conn,
                "SELECT id, slot_time FROM slots WHERE doctor_id = ? AND status = 'OPEN' "
                "AND substr(slot_time, 1, 10) = ? AND (? IS NULL OR slot_time >= ?) ORDER BY slot_time",
                (doc["id"], date, after_ts, after_ts),
            )
            return [
                {
                    "slot_id": r["id"],
                    "slot_time": r["slot_time"],
                    "display": pretty_time(r["slot_time"]),
                    "expected_start": add_minutes(r["slot_time"], doc["delay_mins"]),
                }
                for r in rows
            ]

        result = []
        for doc in doctors:
            result.append({
                "doctor_id": doc["id"], "name": doc["name"], "department": doc["department"],
                "room_no": doc["room_no"], "floor": DEPT_FLOOR.get(doc["department"]),
                "delay_mins": doc["delay_mins"], "status": doc["status"],
                "open_slots": await open_slots(doc),
            })

        alternates = []
        delayed = [d for d in doctors if d["delay_mins"] > 0]
        seen = set()
        for d in delayed:
            peers = await fetch_all(
                conn, "SELECT * FROM doctors WHERE department = ? AND id != ? AND delay_mins = 0 ORDER BY id",
                (d["department"], d["id"]),
            )
            for peer in peers:
                if peer["id"] in seen:
                    continue
                seen.add(peer["id"])
                slots = await open_slots(peer)
                if slots:
                    alternates.append({
                        "doctor_id": peer["id"], "name": peer["name"], "department": peer["department"],
                        "room_no": peer["room_no"], "reason": f"{d['name']} is running {d['delay_mins']} min late",
                        "open_slots": slots,
                    })
    return {"date": date, "doctors": result, "alternates": alternates}


# --------------------------------------------------------------------------- 4. book_appointment

@hms_tool
async def book_appointment(patient_id: str, slot_id: str | None = None, doctor_id: str | None = None,
                           slot_time: str | None = None, reason: str | None = None,
                           prep_instructions: str | None = None, idempotency_key: str | None = None,
                           session_id: str | None = None, channel: str = "VOICE") -> dict:
    async with get_conn() as conn:
        async with transaction(conn):
            if idempotency_key:
                prior = await fetch_one(
                    conn, "SELECT id FROM appointments WHERE idempotency_key = ?", (idempotency_key,)
                )
                if prior:
                    return {
                        "status": "BOOKED", "idempotent_replay": True,
                        "appointment": await _appointment_view(conn, prior["id"]), "whatsapp_message_id": None,
                    }

            patient = await _get_patient(conn, patient_id)
            slot = await _resolve_slot(conn, slot_id, doctor_id, slot_time)
            doctor = await _get_doctor(conn, slot["doctor_id"])
            appt_id = new_id("appt")

            # A HELD slot may only be taken by the waitlisted patient it was offered to.
            offer = None
            if slot["status"] == "HELD":
                offer = await fetch_one(
                    conn, "SELECT id FROM waitlist WHERE offered_slot_id = ? AND patient_id = ? AND status = 'OFFERED'",
                    (slot["id"], patient_id),
                )
            expected = "HELD" if offer else "OPEN"
            cur = await conn.execute(
                "UPDATE slots SET status = 'BOOKED', appointment_id = ? WHERE id = ? AND status = ?",
                (appt_id, slot["id"], expected),
            )
            if cur.rowcount != 1:
                raise HMSError(409, "SLOT_UNAVAILABLE", f"{pretty_time(slot['slot_time'])} with {doctor['name']} "
                               "is no longer available.", slot_id=slot["id"])
            if offer:
                await conn.execute("UPDATE waitlist SET status = 'BOOKED' WHERE id = ?", (offer["id"],))

            token = await _next_opd_token(conn, doctor["department"])
            await conn.execute(
                "INSERT INTO appointments (id, patient_id, doctor_id, slot_id, opd_token, status, reason, "
                "prep_instructions, idempotency_key, created_at) VALUES (?,?,?,?,?,'BOOKED',?,?,?,?)",
                (appt_id, patient_id, doctor["id"], slot["id"], token, reason, prep_instructions,
                 idempotency_key, now_iso()),
            )
            session_id = await _upsert_session(
                conn, patient_id, session_id, journey_state="BOOKED",
                intent_class="BOOK_APPOINTMENT", active_appointment_id=appt_id, last_channel=channel,
            )
            body = (
                "✅ Appointment confirmed\n"
                f"{doctor['name']} ({doctor['department']})\n"
                f"{pretty_date(slot['slot_time'])} · {pretty_time(slot['slot_time'])}\n"
                f"OPD Token: {token}\n"
                f"Room {doctor['room_no']}, {DEPT_FLOOR.get(doctor['department'], '')}\n"
                + (f"Prep: {prep_instructions}\n" if prep_instructions else "")
                + DOCUMENT_CHECKLIST
            )
            p = {"appointment_id": appt_id}
            msg_id = await _insert_whatsapp(
                conn, patient["id"], body,
                _buttons(("confirm", "Confirm", p), ("reschedule", "Reschedule", p), ("cancel", "Cancel", p)),
                session_id=session_id,
            )
            appointment = await _appointment_view(conn, appt_id)
    return {"status": "BOOKED", "idempotent_replay": False, "appointment": appointment,
            "session_id": session_id, "whatsapp_message_id": msg_id}


# --------------------------------------------------------------------------- 5. reschedule_appointment

@hms_tool
async def reschedule_appointment(appointment_id: str, new_slot_id: str | None = None,
                                 new_slot_time: str | None = None, new_doctor_id: str | None = None) -> dict:
    async with get_conn() as conn:
        async with transaction(conn):
            appt = await _appointment_view(conn, appointment_id)
            if appt["status"] != "BOOKED":
                raise HMSError(409, "APPOINTMENT_NOT_ACTIVE", f"Appointment is {appt['status']}, not BOOKED.")
            old_slot = await fetch_one(conn, "SELECT * FROM slots WHERE id = ?", (appt["slot_id"],))
            new_slot = await _resolve_slot(conn, new_slot_id, new_doctor_id or appt["doctor_id"], new_slot_time)
            if new_slot["id"] == old_slot["id"]:
                raise HMSError(409, "SAME_SLOT", "The appointment is already in that slot.")
            new_doctor = await _get_doctor(conn, new_slot["doctor_id"])

            cur = await conn.execute(
                "UPDATE slots SET status = 'BOOKED', appointment_id = ? WHERE id = ? AND status = 'OPEN'",
                (appointment_id, new_slot["id"]),
            )
            if cur.rowcount != 1:
                raise HMSError(409, "SLOT_UNAVAILABLE", f"{pretty_time(new_slot['slot_time'])} with "
                               f"{new_doctor['name']} is no longer available.", slot_id=new_slot["id"])
            await conn.execute(
                "UPDATE slots SET status = 'OPEN', appointment_id = NULL WHERE id = ?", (old_slot["id"],)
            )
            token = appt["opd_token"]
            if new_doctor["department"] != appt["department"]:
                token = await _next_opd_token(conn, new_doctor["department"])
            await conn.execute(
                "UPDATE appointments SET slot_id = ?, doctor_id = ?, opd_token = ? WHERE id = ?",
                (new_slot["id"], new_doctor["id"], token, appointment_id),
            )
            session_id = await _upsert_session(
                conn, appt["patient_id"], None, journey_state="BOOKED", intent_class="RESCHEDULE",
                active_appointment_id=appointment_id,
            )
            body = (
                "🔁 Appointment rescheduled\n"
                f"{new_doctor['name']} ({new_doctor['department']})\n"
                f"{pretty_time(old_slot['slot_time'])} → {pretty_time(new_slot['slot_time'])}, "
                f"{pretty_date(new_slot['slot_time'])}\n"
                f"OPD Token: {token} · Room {new_doctor['room_no']}, {DEPT_FLOOR.get(new_doctor['department'], '')}"
            )
            p = {"appointment_id": appointment_id}
            msg_id = await _insert_whatsapp(
                conn, appt["patient_id"], body,
                _buttons(("confirm", "Confirm", p), ("reschedule", "Reschedule", p), ("cancel", "Cancel", p)),
                session_id=session_id,
            )
            old_slot = await fetch_one(conn, "SELECT * FROM slots WHERE id = ?", (old_slot["id"],))
            backfill = await _backfill_freed_slot(conn, old_slot)
            appointment = await _appointment_view(conn, appointment_id)
    return {
        "status": "RESCHEDULED",
        "appointment": appointment,
        "previous_slot": {"slot_id": old_slot["id"], "slot_time": old_slot["slot_time"]},
        "whatsapp_message_id": msg_id,
        "waitlist_backfill": backfill,
    }


@hms_tool
async def cancel_appointment(appointment_id: str, patient_id: str | None = None,
                             reason: str | None = None, session_id: str | None = None) -> dict:
    """Atomically cancel an active appointment, free its slot, and trigger waitlist backfill."""
    async with get_conn() as conn:
        async with transaction(conn):
            appt = await _appointment_view(conn, appointment_id)
            if patient_id and appt["patient_id"] != patient_id:
                raise HMSError(403, "PATIENT_SCOPE_VIOLATION", "Appointment belongs to another patient.")
            if appt["status"] != "BOOKED":
                raise HMSError(409, "APPOINTMENT_NOT_ACTIVE", f"Appointment is {appt['status']}, not BOOKED.")
            old_slot = await fetch_one(conn, "SELECT * FROM slots WHERE id = ?", (appt["slot_id"],))
            await conn.execute("UPDATE appointments SET status = 'CANCELLED' WHERE id = ?", (appointment_id,))
            await conn.execute("UPDATE slots SET status = 'OPEN', appointment_id = NULL WHERE id = ?", (old_slot["id"],))
            session_id = await _upsert_session(
                conn, appt["patient_id"], session_id, intent_class="CANCEL", active_appointment_id=None,
            )
            body = (
                "❌ Appointment cancelled\n"
                f"{appt['doctor_name']} ({appt['department']})\n"
                f"{pretty_date(old_slot['slot_time'])} · {pretty_time(old_slot['slot_time'])}\n"
                f"OPD Token {appt['opd_token']} has been released."
            )
            msg_id = await _insert_whatsapp(
                conn, appt["patient_id"], body,
                _buttons(("rebook", "Book new slot", {"appointment_id": appointment_id})),
                session_id=session_id,
            )
            await pii_masker.write_audit_log(
                session_id, "APPOINTMENT_CANCELLED", "hms",
                {"appointment_id": appointment_id, "patient_id": appt["patient_id"],
                 "slot_id": old_slot["id"], "reason": pii_masker.mask_text(reason or "caller_request")},
                conn=conn,
            )
            old_slot = await fetch_one(conn, "SELECT * FROM slots WHERE id = ?", (old_slot["id"],))
            backfill = await _backfill_freed_slot(conn, old_slot)
            appointment = await _appointment_view(conn, appointment_id)
    return {
        "status": "CANCELLED",
        "appointment": appointment,
        "freed_slot": {"slot_id": old_slot["id"], "slot_time": old_slot["slot_time"]},
        "whatsapp_message_id": msg_id,
        "waitlist_backfill": backfill,
    }


@hms_tool
async def decline_waitlist_offer(patient_id: str, waitlist_id: str | None = None,
                                 session_id: str | None = None) -> dict:
    """Decline an offered waitlist slot, release the HELD slot, and cascade backfill."""
    async with get_conn() as conn:
        async with transaction(conn):
            offer = await fetch_one(
                conn,
                "SELECT * FROM waitlist WHERE patient_id = ? AND status = 'OFFERED' "
                "AND (? IS NULL OR id = ?) ORDER BY created_at LIMIT 1",
                (patient_id, waitlist_id, waitlist_id),
            )
            if not offer:
                raise HMSError(409, "NO_OPEN_OFFER", "There is no open waitlist offer for this patient.")
            await conn.execute("UPDATE waitlist SET status = 'DECLINED' WHERE id = ?", (offer["id"],))
            backfill = None
            slot_id = offer.get("offered_slot_id")
            if slot_id:
                await conn.execute(
                    "UPDATE slots SET status = 'OPEN', appointment_id = NULL WHERE id = ? AND status = 'HELD'",
                    (slot_id,),
                )
                slot = await fetch_one(conn, "SELECT * FROM slots WHERE id = ?", (slot_id,))
                if slot and slot["status"] == "OPEN":
                    backfill = await _backfill_freed_slot(conn, slot)
            await pii_masker.write_audit_log(
                session_id, "WAITLIST_OFFER_DECLINED", "hms",
                {"waitlist_id": offer["id"], "patient_id": patient_id, "slot_id": slot_id},
                conn=conn,
            )
    return {"status": "DECLINED", "waitlist_id": offer["id"], "slot_id": slot_id, "waitlist_backfill": backfill}


# --------------------------------------------------------------------------- 6. get_queue_status

@hms_tool
async def get_queue_status(appointment_id: str) -> dict:
    async with get_conn() as conn:
        appt = await _appointment_view(conn, appointment_id)
        row = await fetch_one(
            conn,
            """SELECT COUNT(*) AS n FROM appointments a JOIN slots s ON s.id = a.slot_id
               WHERE a.doctor_id = ? AND a.status = 'BOOKED'
                 AND substr(s.slot_time, 1, 10) = ? AND s.slot_time < ?""",
            (appt["doctor_id"], appt["slot_time"][:10], appt["slot_time"]),
        )
    ahead = row["n"]
    return {
        "appointment_id": appointment_id,
        "opd_token": appt["opd_token"],
        "status": appt["status"],
        "doctor_id": appt["doctor_id"],
        "doctor_name": appt["doctor_name"],
        "room_no": appt["room_no"],
        "floor": appt["floor"],
        "slot_time": appt["slot_time"],
        "patients_ahead": ahead,
        "doctor_delay_mins": appt["delay_mins"],
        "estimated_wait_mins": ahead * AVG_CONSULT_MINS + appt["delay_mins"],
        "expected_start": add_minutes(appt["slot_time"], appt["delay_mins"]),
    }


# --------------------------------------------------------------------------- 7. billing & reports

@hms_tool
async def get_billing_and_report_status(patient_id: str) -> dict:
    async with get_conn() as conn:
        patient = await _get_patient(conn, patient_id)
        billing = await fetch_all(conn, "SELECT * FROM billing WHERE patient_id = ? ORDER BY id", (patient_id,))
        labs = await fetch_all(conn, "SELECT * FROM lab_reports WHERE patient_id = ? ORDER BY id", (patient_id,))
    for lab in labs:
        lab["follow_up_booked"] = bool(lab["follow_up_booked"])
    return {
        "patient_id": patient_id,
        "patient_name": patient["name"],
        "payer_type": patient["payer_type"],
        "billing": billing,
        "total_balance_inr": sum(b["balance_inr"] for b in billing),
        "lab_reports": labs,
    }


# --------------------------------------------------------------------------- 8. escalate_to_staff
# Deliberately NOT wrapped in @hms_tool: a safety escalation must succeed even while the
# HMS-timeout fault is being demoed.

async def escalate_to_staff(urgency: str, reason: str, summary: str, session_id: str | None = None,
                            patient_id: str | None = None, entities: dict | None = None) -> dict:
    urgency = urgency.upper()
    if urgency not in {"HIGH", "CRITICAL"}:
        raise HMSError(422, "INVALID_URGENCY", "urgency must be HIGH or CRITICAL.")
    async with get_conn() as conn:
        async with transaction(conn):
            if patient_id:
                await _get_patient(conn, patient_id)
            session_id = await _upsert_session(
                conn, patient_id, session_id, journey_state="ESCALATED", escalation_status="OPEN",
                intent_class="ESCALATION",
            )
            esc_id = new_id("esc")
            # DPDP: the handoff card is broadcast to staff screens — store it masked.
            reason, summary = pii_masker.mask_text(reason), pii_masker.mask_text(summary)
            entities = pii_masker.mask_payload(entities or {})
            await conn.execute(
                "INSERT INTO escalations (id, session_id, patient_id, urgency, reason, summary, entities_json, "
                "status, created_at) VALUES (?,?,?,?,?,?,?,'OPEN',?)",
                (esc_id, session_id, patient_id, urgency, reason, summary, json.dumps(entities), now_iso()),
            )
            await pii_masker.write_audit_log(
                session_id, "ESCALATION_CREATED", "hms",
                {"escalation_id": esc_id, "patient_id": patient_id, "urgency": urgency, "reason": reason,
                 "summary": summary, "entities": entities},
                conn=conn,
            )
            esc = await fetch_one(conn, "SELECT * FROM escalations WHERE id = ?", (esc_id,))
    esc["entities"] = json.loads(esc.pop("entities_json"))
    return {"status": "ESCALATED", "journey_state": "ESCALATED", "escalation": esc}


# --------------------------------------------------------------------------- admin: faults & follow-ups

async def set_faults(hms_timeout: bool | None = None, doctor_delay: dict | None = None) -> dict:
    if hms_timeout is not None:
        config.faults()["hms_timeout"] = bool(hms_timeout)
    affected: list[dict] = []
    async with get_conn() as conn:
        if doctor_delay is not None:
            delay = int(doctor_delay.get("delay_mins", 0))
            if delay < 0:
                raise HMSError(422, "INVALID_DELAY", "delay_mins must be >= 0.")
            cause = doctor_delay.get("reason") or "an emergency OT case"
            async with transaction(conn):
                doctor = await _get_doctor(conn, doctor_delay["doctor_id"])
                await conn.execute(
                    "UPDATE doctors SET delay_mins = ?, status = ? WHERE id = ?",
                    (delay, "DELAYED" if delay else "AVAILABLE", doctor["id"]),
                )
                if delay:
                    appts = await fetch_all(
                        conn,
                        """SELECT a.id, a.patient_id, a.opd_token, s.slot_time, p.name AS patient_name
                           FROM appointments a JOIN slots s ON s.id = a.slot_id JOIN patients p ON p.id = a.patient_id
                           WHERE a.doctor_id = ? AND a.status = 'BOOKED' ORDER BY s.slot_time""",
                        (doctor["id"],),
                    )
                    for a in appts:
                        body = (
                            f"⏱ {doctor['name']} is running about {delay} minutes late due to {cause}.\n"
                            f"Your {pretty_time(a['slot_time'])} appointment ({a['opd_token']}) is now expected "
                            f"around {pretty_time(add_minutes(a['slot_time'], delay))}.\n"
                            f"You can keep your slot or switch to another {doctor['department']} doctor."
                        )
                        p = {"appointment_id": a["id"]}
                        msg_id = await _insert_whatsapp(
                            conn, a["patient_id"], body,
                            _buttons(("keep_slot", "Keep my slot", p), ("see_alternates", "See other doctors", p)),
                        )
                        affected.append({
                            "patient_id": a["patient_id"], "patient_name": a["patient_name"],
                            "appointment_id": a["id"], "slot_time": a["slot_time"],
                            "expected_start": add_minutes(a["slot_time"], delay), "whatsapp_message_id": msg_id,
                        })
        delays = await fetch_all(
            conn, "SELECT id AS doctor_id, delay_mins FROM doctors WHERE delay_mins > 0 ORDER BY id"
        )
    return {"faults": {"hms_timeout": config.faults()["hms_timeout"], "doctor_delays": delays},
            "affected_patients": affected}


async def trigger_followup(type: str, patient_id: str) -> dict:
    type = type.upper()
    async with get_conn() as conn:
        async with transaction(conn):
            patient = await _get_patient(conn, patient_id)
            first = patient["name"].split()[0]
            if type == "UNCLAIMED_LAB_REPORT":
                labs = await fetch_all(
                    conn,
                    "SELECT * FROM lab_reports WHERE patient_id = ? AND status = 'READY' "
                    "AND claim_status = 'UNCLAIMED' AND follow_up_booked = 0 ORDER BY id",
                    (patient_id,),
                )
                if not labs:
                    raise HMSError(409, "NOTHING_TO_FOLLOW_UP", f"{patient['name']} has no unclaimed ready reports.")
                tests = " and ".join(l["test_name"] for l in labs)
                ready = pretty_date(labs[0]["ready_at"][:16])
                # Operations-only wording: no interpretation of values (KB-SAFE-01).
                body = (
                    f"Hello {first}, your {tests} report{'s are' if len(labs) > 1 else ' is'} ready since {ready}. "
                    "You can collect it from the Lab Desk (Ground Floor) or get it here on WhatsApp. "
                    "Would you like to book a follow-up consultation so a doctor can review it with you?"
                )
                p = {"patient_id": patient_id, "lab_report_ids": [l["id"] for l in labs]}
                buttons = _buttons(("book_followup", "Book follow-up", p), ("send_report", "Send report here", p))
                ref = {"lab_report_ids": p["lab_report_ids"]}
            elif type == "NO_SHOW":
                appt = await fetch_one(
                    conn,
                    """SELECT a.id, s.slot_time, d.name AS doctor_name, d.department FROM appointments a
                       JOIN slots s ON s.id = a.slot_id JOIN doctors d ON d.id = a.doctor_id
                       WHERE a.patient_id = ? AND a.status = 'NO_SHOW' ORDER BY s.slot_time DESC LIMIT 1""",
                    (patient_id,),
                )
                if not appt:
                    raise HMSError(409, "NOTHING_TO_FOLLOW_UP", f"{patient['name']} has no missed appointment.")
                body = (
                    f"Hello {first}, we missed you at your {pretty_time(appt['slot_time'])} appointment with "
                    f"{appt['doctor_name']} ({appt['department']}). Would you like to book a new slot?"
                )
                p = {"patient_id": patient_id, "appointment_id": appt["id"]}
                buttons = _buttons(("rebook", "Book new slot", p), ("call_me", "Call me", p))
                ref = {"appointment_id": appt["id"]}
            else:
                raise HMSError(422, "INVALID_FOLLOWUP_TYPE", "type must be UNCLAIMED_LAB_REPORT or NO_SHOW.")

            session_id = await _upsert_session(
                conn, patient_id, None, journey_state="FOLLOW_UP", intent_class=f"FOLLOW_UP_{type}",
                last_channel="WHATSAPP",
            )
            msg_id = await _insert_whatsapp(conn, patient_id, body, buttons, session_id=session_id)
            await pii_masker.write_audit_log(
                session_id, "FOLLOWUP_SENT", "admin",
                {"type": type, "patient_id": patient_id, "whatsapp_message_id": msg_id, **ref}, conn=conn,
            )
    return {"status": "SENT", "type": type, "patient_id": patient_id, "whatsapp_message_id": msg_id,
            "body": body, **ref}


# --------------------------------------------------------------------------- Stage 5: console views & takeover

async def take_over_escalation(escalation_id: str, staff: str = "nurse_station") -> dict:
    """A human accepts the warm handoff. The AI stays on its hold script from now on (orchestrator)."""
    async with get_conn() as conn:
        async with transaction(conn):
            esc = await fetch_one(conn, "SELECT * FROM escalations WHERE id = ?", (escalation_id,))
            if not esc:
                raise HMSError(404, "ESCALATION_NOT_FOUND", f"No escalation '{escalation_id}'.")
            if esc["status"] != "OPEN":
                raise HMSError(409, "ESCALATION_NOT_OPEN", f"Escalation is already {esc['status']}.")
            await conn.execute("UPDATE escalations SET status = 'TAKEN_OVER' WHERE id = ?", (escalation_id,))
            await conn.execute(
                "UPDATE journey_sessions SET escalation_status = 'TAKEN_OVER', updated_at = ? WHERE session_id = ?",
                (now_iso(), esc["session_id"]),
            )
            await pii_masker.write_audit_log(
                esc["session_id"], "ESCALATION_TAKEN_OVER", staff,
                {"escalation_id": escalation_id, "urgency": esc["urgency"], "reason": esc["reason"]}, conn=conn,
            )
            esc = await fetch_one(conn, "SELECT * FROM escalations WHERE id = ?", (escalation_id,))
    esc["entities"] = json.loads(esc.pop("entities_json") or "{}")
    return {"status": "TAKEN_OVER", "taken_over_by": staff, "escalation": esc}


async def resolve_escalation(escalation_id: str, staff: str = "nurse_station",
                             return_to_ai: bool = True, note: str | None = None) -> dict:
    """Resolve an escalation and optionally return the journey to AI handling."""
    async with get_conn() as conn:
        async with transaction(conn):
            esc = await fetch_one(conn, "SELECT * FROM escalations WHERE id = ?", (escalation_id,))
            if not esc:
                raise HMSError(404, "ESCALATION_NOT_FOUND", f"No escalation '{escalation_id}'.")
            if esc["status"] == "RESOLVED":
                raise HMSError(409, "ESCALATION_ALREADY_RESOLVED", "Escalation is already RESOLVED.")
            resolved_at = now_iso()
            await conn.execute(
                "UPDATE escalations SET status = 'RESOLVED', resolved_at = ? WHERE id = ?",
                (resolved_at, escalation_id),
            )
            sess = await fetch_one(conn, "SELECT * FROM journey_sessions WHERE session_id = ?", (esc["session_id"],))
            previous_state = sess["journey_state"] if sess else "ESCALATED"
            new_state = previous_state
            if sess:
                if return_to_ai:
                    active_appt = None
                    if sess["active_appointment_id"]:
                        active_appt = await fetch_one(
                            conn, "SELECT id, status FROM appointments WHERE id = ? AND status = 'BOOKED'",
                            (sess["active_appointment_id"],),
                        )
                    elif sess["patient_id"]:
                        active_appt = await fetch_one(
                            conn,
                            "SELECT a.id, a.status FROM appointments a JOIN slots s ON s.id = a.slot_id "
                            "WHERE a.patient_id = ? AND a.status = 'BOOKED' ORDER BY s.slot_time LIMIT 1",
                            (sess["patient_id"],),
                        )
                    try:
                        entities = json.loads(sess.get("extracted_entities_json") or "{}")
                    except json.JSONDecodeError:
                        entities = {}
                    if active_appt:
                        new_state = "PRE_VISIT" if entities.get("visit_confirmed") else "BOOKED"
                    elif sess["patient_id"]:
                        new_state = "INTAKE"
                    elif sess["phone_masked"]:
                        new_state = "VERIFYING"
                    else:
                        new_state = "NEW"
                await conn.execute(
                    "UPDATE journey_sessions SET escalation_status = 'RESOLVED', journey_state = ?, updated_at = ? "
                    "WHERE session_id = ?",
                    (new_state, resolved_at, esc["session_id"]),
                )
                if previous_state != new_state:
                    await pii_masker.write_audit_log(
                        esc["session_id"], "STATE_TRANSITION", staff,
                        {"from": previous_state, "to": new_state, "trigger": "escalation_resolved"}, conn=conn,
                    )
            await pii_masker.write_audit_log(
                esc["session_id"], "ESCALATION_RESOLVED", staff,
                {"escalation_id": escalation_id, "previous_status": esc["status"], "return_to_ai": return_to_ai,
                 "journey_state": new_state, "note": pii_masker.mask_text(note) if note else None},
                conn=conn,
            )
            esc = await fetch_one(conn, "SELECT * FROM escalations WHERE id = ?", (escalation_id,))
    esc["entities"] = json.loads(esc.pop("entities_json") or "{}")
    return {
        "status": "RESOLVED",
        "resolved_by": staff,
        "resolved_at": resolved_at,
        "previous_state": previous_state,
        "journey_state": new_state,
        "return_to_ai": return_to_ai,
        "escalation": esc,
    }


def _audit_summary(event_type: str, payload: dict) -> str:
    if event_type == "SAFETY_DECISION":
        return f"{payload.get('action', 'ALLOW')} ({payload.get('gate_triggered', 'NONE')} · {payload.get('reason', '')})"
    if event_type == "TOOL_CALL":
        return f"{payload.get('tool', '?')} → {payload.get('status', '')}"
    if event_type == "TOOL_FAILURE":
        err = payload.get("error") or {}
        return f"{payload.get('tool', '?')} failed ({err.get('code', 'ERROR')})"
    if event_type == "STATE_TRANSITION":
        return f"{payload.get('from', '?')} → {payload.get('to', '?')} ({payload.get('trigger', '')})"
    if event_type == "AGENT_REPLY":
        guard = f" · guard={payload['guard']}" if payload.get("guard") else ""
        return f"{payload.get('journey_state', '')}{guard}"
    if event_type == "ESCALATION_CREATED":
        return f"{payload.get('urgency', '')} · {payload.get('reason', '')}"
    if event_type in ("ESCALATION_TAKEN_OVER", "ESCALATION_RESOLVED"):
        return f"{payload.get('escalation_id', '')}"
    if event_type == "WHATSAPP_ACTION":
        return f"{payload.get('action', '')} → {payload.get('journey_state', '')}"
    if event_type == "DATA_PROBING_BLOCKED":
        return f"Blocked cross-patient probe ({payload.get('named_patient_id', '')})"
    if event_type == "OUTPUT_GUARD_BLOCKED":
        return f"Blocked unsafe reply ({payload.get('guard', '')})"
    if event_type == "PHI_IDENTITY_VERIFIED":
        return f"Verified shared-phone identity via {payload.get('method', 'details')}"
    if event_type == "PHI_IDENTITY_MISMATCH":
        return f"Blocked PHI disclosure ({payload.get('method', 'mismatch')})"
    if event_type == "NO_SHOW_RECOVERY_SENT":
        return f"Sent no-show recovery ({payload.get('appointment_id', '')})"
    return event_type.replace("_", " ").title()


async def list_audit_logs(session_id: str | None = None, limit: int = 50) -> dict:
    """Return newest-first PII-masked audit log entries."""
    lim = min(max(int(limit or 50), 1), 200)
    sid = (session_id or "").strip() or None
    async with get_conn() as conn:
        if sid:
            rows = await fetch_all(
                conn,
                "SELECT id, session_id, event_type, actor, payload_masked_json, latency_ms, created_at "
                "FROM audit_logs WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (sid, lim),
            )
        else:
            rows = await fetch_all(
                conn,
                "SELECT id, session_id, event_type, actor, payload_masked_json, latency_ms, created_at "
                "FROM audit_logs ORDER BY id DESC LIMIT ?",
                (lim,),
            )
    entries = []
    for r in rows:
        try:
            payload = json.loads(r.pop("payload_masked_json") or "{}")
        except json.JSONDecodeError:
            payload = {}
        payload = pii_masker.mask_payload(payload)
        entries.append({
            "id": r["id"],
            "created_at": r["created_at"],
            "session_id": r["session_id"],
            "actor": r["actor"],
            "event_type": r["event_type"],
            "latency_ms": r["latency_ms"],
            "payload": payload,
            "summary": pii_masker.mask_text(_audit_summary(r["event_type"], payload)),
        })
    return {"entries": entries, "count": len(entries), "session_id": sid}


async def opd_snapshot() -> dict:
    """Everything the OPD Command / Supervisor tabs render, masked (no raw phone / Aadhaar / ABHA)."""
    async with get_conn() as conn:
        doctors = await fetch_all(
            conn, "SELECT id, name, department, room_no, delay_mins, status FROM doctors ORDER BY id")
        waitlist = await fetch_all(
            conn,
            """SELECT w.id, w.patient_id, p.name AS patient_name, w.department, w.doctor_id, w.preferred_window,
                      w.priority, w.status, w.offered_slot_id, s.slot_time AS offered_slot_time, w.created_at
               FROM waitlist w JOIN patients p ON p.id = w.patient_id
               LEFT JOIN slots s ON s.id = w.offered_slot_id
               ORDER BY w.priority, w.created_at""")
        reports = await fetch_all(
            conn,
            """SELECT l.id, l.patient_id, p.name AS patient_name, l.test_name, l.status, l.ready_at,
                      l.claim_status, l.follow_up_booked
               FROM lab_reports l JOIN patients p ON p.id = l.patient_id
               WHERE l.status = 'READY' AND l.claim_status = 'UNCLAIMED'
               ORDER BY l.ready_at, l.id""")
        escalations = await fetch_all(
            conn, "SELECT * FROM escalations ORDER BY created_at DESC, rowid DESC LIMIT 20")
        sessions = await fetch_all(
            conn,
            """SELECT j.session_id, j.patient_id, p.name AS patient_name, j.phone_masked, j.language_mode,
                      j.journey_state, j.intent_class, j.active_appointment_id, j.last_channel,
                      j.escalation_status, j.updated_at
               FROM journey_sessions j LEFT JOIN patients p ON p.id = j.patient_id
               ORDER BY j.updated_at DESC LIMIT 20""")
        patients = await fetch_all(conn, "SELECT id, name, phone FROM patients ORDER BY mrn")
        sent = await fetch_all(
            conn, "SELECT payload_masked_json, created_at FROM audit_logs WHERE event_type = 'FOLLOWUP_SENT' ORDER BY id")
        no_show_rows = await fetch_all(
            conn,
            """SELECT a.id, a.patient_id, p.name AS patient_name, a.doctor_id, d.name AS doctor_name,
                      d.department, s.slot_time, a.opd_token
               FROM appointments a
               JOIN patients p ON p.id = a.patient_id
               JOIN doctors d ON d.id = a.doctor_id
               JOIN slots s ON s.id = a.slot_id
               WHERE a.status = 'NO_SHOW'
               ORDER BY s.slot_time DESC, a.id""",
        )
        recovery_logs = await fetch_all(
            conn,
            "SELECT event_type, payload_masked_json, created_at FROM audit_logs "
            "WHERE event_type IN ('NO_SHOW_RECOVERY_SENT', 'FOLLOWUP_SENT') ORDER BY id",
        )
    followups: dict[str, str] = {}
    for row in sent:
        for lab_id in json.loads(row["payload_masked_json"]).get("lab_report_ids") or []:
            followups[lab_id] = row["created_at"]
    for r in reports:
        r["follow_up_sent_at"] = followups.get(r["id"])
    no_show_sent: dict[str, str] = {}
    for row in recovery_logs:
        payload = json.loads(row["payload_masked_json"] or "{}")
        if row["event_type"] == "NO_SHOW_RECOVERY_SENT" or payload.get("type") == "NO_SHOW":
            aid = payload.get("appointment_id")
            if aid:
                no_show_sent[aid] = row["created_at"]
    for ns in no_show_rows:
        ns["estimated_fee_inr"] = DEPT_CONSULT_FEE_INR.get(ns["department"], DEFAULT_CONSULT_FEE_INR)
        ns["recovery_sent_at"] = no_show_sent.get(ns["id"])
    for e in escalations:
        e["entities"] = json.loads(e.pop("entities_json") or "{}")
    for p in patients:
        p["phone_masked"] = mask_phone(p.pop("phone"))
    return pii_masker.mask_payload({
        "faults": {"hms_timeout": bool(config.faults().get("hms_timeout"))},
        "doctors": doctors, "waitlist": waitlist, "unclaimed_reports": reports,
        "no_shows": no_show_rows, "escalations": escalations, "sessions": sessions, "patients": patients,
    })


async def recover_no_show(appointment_id: str) -> dict:
    """Send WhatsApp recovery outreach for a specific NO_SHOW appointment."""
    async with get_conn() as conn:
        async with transaction(conn):
            appt = await _appointment_view(conn, appointment_id)
            if appt["status"] != "NO_SHOW":
                raise HMSError(409, "APPOINTMENT_NOT_NO_SHOW",
                               f"Appointment '{appointment_id}' has status {appt['status']}, not NO_SHOW.")
            first = appt["patient_name"].split()[0]
            body = (
                f"Hello {first}, we missed you at your {pretty_time(appt['slot_time'])} appointment with "
                f"{appt['doctor_name']} ({appt['department']}). Would you like to book a new slot?"
            )
            p = {"patient_id": appt["patient_id"], "appointment_id": appt["id"]}
            buttons = _buttons(("rebook", "Book new slot", p), ("call_me", "Call me", p))
            session_id = await _upsert_session(
                conn, appt["patient_id"], None, journey_state="FOLLOW_UP",
                intent_class="FOLLOW_UP_NO_SHOW", last_channel="WHATSAPP",
            )
            msg_id = await _insert_whatsapp(conn, appt["patient_id"], body, buttons, session_id=session_id)
            fee = DEPT_CONSULT_FEE_INR.get(appt["department"], DEFAULT_CONSULT_FEE_INR)
            await pii_masker.write_audit_log(
                session_id, "NO_SHOW_RECOVERY_SENT", "admin",
                {"appointment_id": appt["id"], "patient_id": appt["patient_id"],
                 "department": appt["department"], "whatsapp_message_id": msg_id, "estimated_fee_inr": fee},
                conn=conn,
            )
    return {
        "status": "SENT",
        "appointment_id": appt["id"],
        "patient_id": appt["patient_id"],
        "session_id": session_id,
        "whatsapp_message_id": msg_id,
        "body": body,
        "estimated_fee_inr": fee,
    }


async def get_admin_kpis() -> dict:
    """Compute live hospital operational KPIs and protected revenue from SQLite."""
    async with get_conn() as conn:
        sess_row = await fetch_one(
            conn,
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN escalation_status IN ('NONE', 'RESOLVED') THEN 1 ELSE 0 END) AS contained "
            "FROM journey_sessions",
        )
        esc_rows = await fetch_all(conn, "SELECT urgency, status FROM escalations")
        waitlist_rows = await fetch_all(
            conn, "SELECT department FROM waitlist WHERE status IN ('OFFERED', 'BOOKED')",
        )
        no_show_rows = await fetch_all(
            conn,
            "SELECT a.id, d.department FROM appointments a JOIN doctors d ON d.id = a.doctor_id "
            "WHERE a.status = 'NO_SHOW'",
        )
        followup_rows = await fetch_all(
            conn,
            "SELECT a.id, d.department FROM appointments a JOIN doctors d ON d.id = a.doctor_id "
            "WHERE a.status = 'BOOKED' AND a.idempotency_key LIKE 'followup:%'",
        )
        recovery_logs = await fetch_all(
            conn,
            "SELECT event_type, payload_masked_json FROM audit_logs "
            "WHERE event_type IN ('NO_SHOW_RECOVERY_SENT', 'FOLLOWUP_SENT')",
        )

    total_calls = int((sess_row or {}).get("total") or 0)
    contained_calls = int((sess_row or {}).get("contained") or 0)
    ai_containment_pct = round((contained_calls / total_calls) * 100, 1) if total_calls else 100.0

    escalations_total = len(esc_rows)
    escalations_active = sum(1 for e in esc_rows if e["status"] in ("OPEN", "TAKEN_OVER"))
    by_urgency = {
        "CRITICAL": sum(1 for e in esc_rows if e["urgency"] == "CRITICAL"),
        "HIGH": sum(1 for e in esc_rows if e["urgency"] == "HIGH"),
    }

    recovered_no_show_ids: set[str] = set()
    for row in recovery_logs:
        payload = json.loads(row["payload_masked_json"] or "{}")
        if row["event_type"] == "NO_SHOW_RECOVERY_SENT" or payload.get("type") == "NO_SHOW":
            if payload.get("appointment_id"):
                recovered_no_show_ids.add(payload["appointment_id"])

    no_shows_recovered_rows = [ns for ns in no_show_rows if ns["id"] in recovered_no_show_ids]
    no_shows_pending = len(no_show_rows) - len(no_shows_recovered_rows)

    waitlist_fee = sum(DEPT_CONSULT_FEE_INR.get(w["department"], DEFAULT_CONSULT_FEE_INR) for w in waitlist_rows)
    noshow_fee = sum(
        DEPT_CONSULT_FEE_INR.get(ns["department"], DEFAULT_CONSULT_FEE_INR) for ns in no_shows_recovered_rows
    )
    followup_fee = sum(
        DEPT_CONSULT_FEE_INR.get(fu["department"], DEFAULT_CONSULT_FEE_INR) for fu in followup_rows
    )

    waitlist_recovered = len(waitlist_rows)
    no_shows_recovered = len(no_shows_recovered_rows)
    slots_recovered = waitlist_recovered + no_shows_recovered + len(followup_rows)
    revenue_protected_inr = waitlist_fee + noshow_fee + followup_fee

    return {
        "total_calls": total_calls,
        "contained_calls": contained_calls,
        "ai_containment_pct": ai_containment_pct,
        "escalations_total": escalations_total,
        "escalations_active": escalations_active,
        "escalations_by_urgency": by_urgency,
        "slots_recovered": slots_recovered,
        "waitlist_recovered": waitlist_recovered,
        "no_shows_pending": no_shows_pending,
        "no_shows_recovered": no_shows_recovered,
        "revenue_protected_inr": revenue_protected_inr,
    }


async def whatsapp_messages(patient_id: str, limit: int = 50) -> dict:
    async with get_conn() as conn:
        patient = await _get_patient(conn, patient_id)
        rows = await fetch_all(
            conn,
            """SELECT * FROM (SELECT rowid AS _r, id, patient_id, session_id, sender, body, action_buttons_json,
                                     created_at FROM whatsapp_messages WHERE patient_id = ?
                              ORDER BY created_at DESC, rowid DESC LIMIT ?)
               ORDER BY created_at, _r""",
            (patient_id, limit))
    for r in rows:
        r.pop("_r")
        r["action_buttons"] = json.loads(r.pop("action_buttons_json") or "[]")
    return pii_masker.mask_payload({
        "patient": {"id": patient["id"], "name": patient["name"], "mrn": patient["mrn"],
                    "phone_masked": mask_phone(patient["phone"])},
        "messages": rows,
    })
