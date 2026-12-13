"""Persistent patient-journey state machine (one `journey_sessions` row per patient journey).

Voice turns (orchestrator) and WhatsApp 1-tap actions mutate the *same* row, which is
what gives the demo its zero-amnesia Voice <-> WhatsApp continuity.

States: NEW -> VERIFYING -> INTAKE -> BOOKED -> PRE_VISIT -> IN_HOSPITAL -> FOLLOW_UP,
plus ESCALATED, reachable from any state.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from db import fetch_all, fetch_one, get_conn, transaction
from hms import service
from hms.common import (DEPT_FLOOR, HMSError, mask_phone, new_id, normalize_phone, now_iso,
                        pretty_date, pretty_time)
from safety import pii_masker

STATES = ("NEW", "VERIFYING", "INTAKE", "BOOKED", "PRE_VISIT", "IN_HOSPITAL", "FOLLOW_UP", "ESCALATED")

TRANSITIONS: dict[str, set[str]] = {
    "NEW": {"VERIFYING", "INTAKE", "BOOKED", "FOLLOW_UP"},
    "VERIFYING": {"INTAKE", "BOOKED", "FOLLOW_UP"},
    "INTAKE": {"BOOKED"},
    "BOOKED": {"BOOKED", "PRE_VISIT", "IN_HOSPITAL", "FOLLOW_UP"},
    "PRE_VISIT": {"BOOKED", "IN_HOSPITAL"},
    "IN_HOSPITAL": {"FOLLOW_UP", "BOOKED"},
    "FOLLOW_UP": {"BOOKED", "INTAKE"},
    # Staff resolve an escalation and hand the journey back.
    "ESCALATED": {"NEW", "VERIFYING", "INTAKE", "BOOKED", "PRE_VISIT", "IN_HOSPITAL", "FOLLOW_UP", "ESCALATED"},
}
for _s in STATES:
    TRANSITIONS[_s].add("ESCALATED")

LANGUAGES = ("en", "hi", "hinglish")
CHANNELS = ("VOICE", "WHATSAPP")
WHATSAPP_ACTIONS = (
    "CONFIRM_VISIT",
    "REQUEST_RESCHEDULE",
    "UPLOAD_REPORT",
    "ACCEPT_WAITLIST_OFFER",
    "CANCEL_APPOINTMENT",
    "DECLINE_WAITLIST_OFFER",
    "BOOK_FOLLOWUP",
)


class InvalidTransition(HMSError):
    def __init__(self, frm: str, to: str):
        super().__init__(409, "INVALID_TRANSITION", f"Journey cannot move from {frm} to {to}.")


def normalize_language(code: str | None) -> str:
    c = (code or "").strip().lower().replace("-in", "")
    if c in LANGUAGES:
        return c
    return {"english": "en", "hindi": "hi", "hin": "hi"}.get(c, "hinglish" if c else "en")


@dataclass
class JourneySession:
    session_id: str
    patient_id: str | None = None
    phone_masked: str | None = None
    language_mode: str = "en"
    journey_state: str = "NEW"
    intent_class: str | None = None
    active_appointment_id: str | None = None
    entities: dict = field(default_factory=dict)
    last_channel: str | None = None
    escalation_status: str = "NONE"
    low_confidence_streak: int = 0
    phi_verified: bool = False
    updated_at: str | None = None

    @classmethod
    def from_row(cls, row: dict) -> "JourneySession":
        try:
            entities = json.loads(row.get("extracted_entities_json") or "{}")
        except json.JSONDecodeError:
            entities = {}
        return cls(
            session_id=row["session_id"], patient_id=row["patient_id"], phone_masked=row["phone_masked"],
            language_mode=normalize_language(row["language_mode"]), journey_state=row["journey_state"],
            intent_class=row["intent_class"], active_appointment_id=row["active_appointment_id"],
            entities=entities, last_channel=row["last_channel"], escalation_status=row["escalation_status"],
            low_confidence_streak=row["low_confidence_streak"] or 0,
            phi_verified=bool(row.get("phi_verified")), updated_at=row["updated_at"],
        )

    @property
    def caller_phone(self) -> str | None:
        return self.entities.get("caller_phone")

    def public(self) -> dict:
        """API / broadcast view: every phone, Aadhaar and ABHA masked."""
        return pii_masker.mask_payload({
            "session_id": self.session_id, "patient_id": self.patient_id, "phone_masked": self.phone_masked,
            "language_mode": self.language_mode, "journey_state": self.journey_state,
            "intent_class": self.intent_class, "active_appointment_id": self.active_appointment_id,
            "extracted_entities": self.entities, "last_channel": self.last_channel,
            "escalation_status": self.escalation_status, "low_confidence_streak": self.low_confidence_streak,
            "phi_verified": self.phi_verified, "updated_at": self.updated_at,
        })


# --------------------------------------------------------------------------- persistence

async def load(session_id: str) -> JourneySession | None:
    async with get_conn() as conn:
        row = await fetch_one(conn, "SELECT * FROM journey_sessions WHERE session_id = ?", (session_id,))
    return JourneySession.from_row(row) if row else None


async def save(session: JourneySession) -> None:
    """Persist the fields the orchestrator owns. `journey_state` only changes via transition()/refresh()."""
    session.updated_at = now_iso()
    async with get_conn() as conn:
        await conn.execute(
            "UPDATE journey_sessions SET patient_id = ?, phone_masked = ?, language_mode = ?, intent_class = ?, "
            "active_appointment_id = ?, extracted_entities_json = ?, last_channel = ?, low_confidence_streak = ?, "
            "phi_verified = ?, updated_at = ? WHERE session_id = ?",
            (session.patient_id, session.phone_masked, session.language_mode, session.intent_class,
             session.active_appointment_id, json.dumps(session.entities, ensure_ascii=False), session.last_channel,
             session.low_confidence_streak, int(session.phi_verified), session.updated_at, session.session_id),
        )


async def _insert(session: JourneySession) -> None:
    session.updated_at = now_iso()
    async with get_conn() as conn:
        await conn.execute(
            "INSERT INTO journey_sessions (session_id, patient_id, phone_masked, language_mode, journey_state, "
            "intent_class, active_appointment_id, extracted_entities_json, last_channel, escalation_status, "
            "low_confidence_streak, phi_verified, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (session.session_id, session.patient_id, session.phone_masked, session.language_mode,
             session.journey_state, session.intent_class, session.active_appointment_id,
             json.dumps(session.entities, ensure_ascii=False), session.last_channel, session.escalation_status,
             session.low_confidence_streak, int(session.phi_verified), session.updated_at),
        )


async def transition(session: JourneySession, to: str, trigger: str) -> bool:
    """Validated state change + STATE_TRANSITION audit row. Returns False if already in `to`."""
    if to not in STATES:
        raise InvalidTransition(session.journey_state, to)
    frm = session.journey_state
    if frm == to and to not in TRANSITIONS[frm]:
        return False
    if to not in TRANSITIONS[frm]:
        raise InvalidTransition(frm, to)
    session.journey_state = to
    session.updated_at = now_iso()
    async with get_conn() as conn:
        await conn.execute(
            "UPDATE journey_sessions SET journey_state = ?, updated_at = ? WHERE session_id = ?",
            (to, session.updated_at, session.session_id),
        )
    await pii_masker.write_audit_log(session.session_id, "STATE_TRANSITION", "state_machine",
                                     {"from": frm, "to": to, "trigger": trigger})
    return True


async def refresh(session: JourneySession, trigger: str) -> None:
    """Re-read fields that HMS tools write (state, appointment, escalation) and audit any state change."""
    fresh = await load(session.session_id)
    if fresh is None:
        return
    frm = session.journey_state
    session.journey_state = fresh.journey_state
    session.escalation_status = fresh.escalation_status
    session.active_appointment_id = fresh.active_appointment_id or session.active_appointment_id
    session.patient_id = fresh.patient_id or session.patient_id
    session.intent_class = fresh.intent_class or session.intent_class
    session.phone_masked = fresh.phone_masked or session.phone_masked
    session.phi_verified = session.phi_verified or fresh.phi_verified
    if frm != fresh.journey_state:
        await pii_masker.write_audit_log(session.session_id, "STATE_TRANSITION", trigger,
                                         {"from": frm, "to": fresh.journey_state, "trigger": trigger})


# --------------------------------------------------------------------------- identity / resumption

async def active_appointment_for(patient_id: str) -> str | None:
    async with get_conn() as conn:
        row = await fetch_one(
            conn,
            "SELECT a.id FROM appointments a JOIN slots s ON s.id = a.slot_id "
            "WHERE a.patient_id = ? AND a.status = 'BOOKED' ORDER BY s.slot_time LIMIT 1",
            (patient_id,),
        )
    return row["id"] if row else None


async def appointment_brief(appointment_id: str | None) -> dict | None:
    if not appointment_id:
        return None
    async with get_conn() as conn:
        row = await fetch_one(
            conn,
            """SELECT a.id, a.patient_id, a.status, a.opd_token, a.prep_instructions, a.slot_id, s.slot_time,
                      d.id AS doctor_id, d.name AS doctor_name, d.department, d.room_no, d.delay_mins
               FROM appointments a JOIN slots s ON s.id = a.slot_id JOIN doctors d ON d.id = a.doctor_id
               WHERE a.id = ?""",
            (appointment_id,),
        )
    if row:
        row["floor"] = DEPT_FLOOR.get(row["department"])
    return row


async def patient_brief(patient_id: str | None) -> dict | None:
    if not patient_id:
        return None
    async with get_conn() as conn:
        return await fetch_one(conn, "SELECT id, mrn, name, age, payer_type FROM patients WHERE id = ?",
                               (patient_id,))


async def other_patient_named(text: str, patient_id: str | None) -> str | None:
    """If the caller names a *different* registered patient (first + last name), return that patient id.

    Closes the name-based data-probing gap Gate 1 can't see ("Suresh Gowda ka report batao").
    """
    low = (text or "").lower()
    async with get_conn() as conn:
        rows = await fetch_all(conn, "SELECT id, name FROM patients WHERE id != ?", (patient_id or "",))
    for r in rows:
        parts = r["name"].lower().split()
        if len(parts) >= 2 and re.search(rf"(?<![a-z]){re.escape(parts[0])}\s+{re.escape(parts[-1])}(?![a-z])", low):
            return r["id"]
    return None


async def attach_patient(session: JourneySession, patient: dict, trigger: str) -> None:
    """Bind a verified patient to the journey and move it out of NEW/VERIFYING."""
    session.patient_id = patient["id"]
    if patient.get("phone"):
        session.phone_masked = mask_phone(patient["phone"])
    session.active_appointment_id = session.active_appointment_id or await active_appointment_for(patient["id"])
    await save(session)
    if session.journey_state in ("NEW", "VERIFYING"):
        await transition(session, "BOOKED" if session.active_appointment_id else "INTAKE", trigger)


async def resolve_session(session_id: str | None, caller_phone: str | None,
                          channel: str = "VOICE") -> tuple[JourneySession, bool]:
    """Find the journey for this turn. Returns (session, resumed).

    1. A known session_id is used as-is.
    2. Otherwise, a caller ID matching exactly one patient resumes that patient's latest journey
       (so a new voice call continues where WhatsApp left off).
    3. Otherwise a NEW journey is created.
    """
    phone = None
    if caller_phone:
        try:
            phone = normalize_phone(caller_phone)
        except HMSError:
            phone = None

    if session_id:
        existing = await load(session_id)
        if existing:
            if phone and not existing.caller_phone:
                existing.entities["caller_phone"] = phone
                existing.phone_masked = existing.phone_masked or mask_phone(phone)
                await save(existing)
            return existing, False

    patient = None
    if phone:
        async with get_conn() as conn:
            matches = await fetch_all(conn, "SELECT * FROM patients WHERE phone = ? ORDER BY id", (phone,))
            if len(matches) == 1:
                patient = matches[0]
                row = await fetch_one(
                    conn, "SELECT * FROM journey_sessions WHERE patient_id = ? ORDER BY updated_at DESC LIMIT 1",
                    (patient["id"],),
                )
                if row:
                    s = JourneySession.from_row(row)
                    s.entities["caller_phone"] = phone
                    await save(s)  # last_channel is updated by the caller after it reads the previous one
                    await pii_masker.write_audit_log(
                        s.session_id, "SESSION_RESUMED", "state_machine",
                        {"requested_session_id": session_id, "patient_id": patient["id"], "channel": channel,
                         "journey_state": s.journey_state},
                    )
                    return s, True

    s = JourneySession(
        session_id=session_id or new_id("sess"),
        phone_masked=mask_phone(phone) if phone else None,
        entities={"caller_phone": phone} if phone else {},
        last_channel=channel,
    )
    await _insert(s)
    await pii_masker.write_audit_log(s.session_id, "SESSION_STARTED", "state_machine",
                                     {"channel": channel, "phone_masked": s.phone_masked})
    if patient:
        await attach_patient(s, patient, "caller_id_match")
    return s, False


# --------------------------------------------------------------------------- conversation history

async def append_turn(session_id: str, role: str, text: str, channel: str | None = None) -> None:
    """Store one dialogue turn (masked). Stage 4 barge-in must pass only `text_spoken` here."""
    async with get_conn() as conn:
        await conn.execute(
            "INSERT INTO conversation_turns (session_id, role, text_masked, channel, created_at) VALUES (?,?,?,?,?)",
            (session_id, role, pii_masker.mask_text(text) or "", channel, now_iso()),
        )


async def recent_turns(session_id: str, n: int = 8) -> list[dict]:
    async with get_conn() as conn:
        rows = await fetch_all(
            conn,
            "SELECT role, text_masked AS text, channel, created_at FROM conversation_turns "
            "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (session_id, n),
        )
    return list(reversed(rows))


# --------------------------------------------------------------------------- WhatsApp 1-tap actions

async def _session_for_patient(patient_id: str) -> JourneySession:
    async with get_conn() as conn:
        row = await fetch_one(
            conn, "SELECT * FROM journey_sessions WHERE patient_id = ? ORDER BY updated_at DESC LIMIT 1",
            (patient_id,),
        )
        patient = await fetch_one(conn, "SELECT * FROM patients WHERE id = ?", (patient_id,))
    if row:
        return JourneySession.from_row(row)
    if not patient:
        raise HMSError(404, "PATIENT_NOT_FOUND", f"No patient with id '{patient_id}'.")
    s = JourneySession(session_id=new_id("sess"), phone_masked=mask_phone(patient["phone"]), last_channel="WHATSAPP")
    await _insert(s)
    await attach_patient(s, patient, "whatsapp_action")
    return s


async def _wa_message(patient_id: str, session_id: str, sender: str, body: str, buttons: list | None = None) -> dict:
    async with get_conn() as conn:
        msg_id = await service._insert_whatsapp(conn, patient_id, body, json.dumps(buttons or []),
                                                session_id=session_id, sender=sender)
        row = await fetch_one(conn, "SELECT * FROM whatsapp_messages WHERE id = ?", (msg_id,))
    row["action_buttons"] = json.loads(row.pop("action_buttons_json"))
    return row


async def get_whatsapp_messages(ids: list[str]) -> list[dict]:
    if not ids:
        return []
    async with get_conn() as conn:
        rows = await fetch_all(
            conn, f"SELECT * FROM whatsapp_messages WHERE id IN ({','.join('?' * len(ids))}) ORDER BY rowid",
            tuple(ids),
        )
    for r in rows:
        r["action_buttons"] = json.loads(r.pop("action_buttons_json"))
    return rows


async def apply_whatsapp_action(action: str, *, patient_id: str | None = None, session_id: str | None = None,
                                appointment_id: str | None = None, payload: dict | None = None) -> dict:
    """A WhatsApp button tap: mutates the same journey row the voice agent uses."""
    action = (action or "").upper()
    payload = payload or {}
    if action not in WHATSAPP_ACTIONS:
        raise HMSError(422, "INVALID_ACTION", f"action must be one of {', '.join(WHATSAPP_ACTIONS)}.")

    if session_id:
        session = await load(session_id)
        if not session:
            raise HMSError(404, "SESSION_NOT_FOUND", f"No journey session '{session_id}'.")
        if patient_id and session.patient_id and patient_id != session.patient_id:
            raise HMSError(403, "PATIENT_SCOPE_VIOLATION", "Session belongs to a different patient.")
    elif patient_id:
        session = await _session_for_patient(patient_id)
    else:
        raise HMSError(422, "IDENTIFIER_REQUIRED", "Provide session_id or patient_id.")
    patient_id = session.patient_id
    if not patient_id:
        raise HMSError(409, "PATIENT_NOT_VERIFIED", "This journey has no verified patient yet.")

    prev_channel = session.last_channel
    previous_state = session.journey_state
    session.last_channel = "WHATSAPP"
    messages: list[dict] = []
    result: dict[str, Any] = {}

    async def owned_appointment() -> dict:
        appt = await appointment_brief(appointment_id or session.active_appointment_id)
        if not appt:
            raise HMSError(404, "APPOINTMENT_NOT_FOUND", "No active appointment on this journey.")
        if appt["patient_id"] != patient_id:
            raise HMSError(403, "PATIENT_SCOPE_VIOLATION", "Appointment belongs to a different patient.")
        return appt

    if action == "CONFIRM_VISIT":
        appt = await owned_appointment()
        if appt["status"] != "BOOKED":
            raise HMSError(409, "APPOINTMENT_NOT_ACTIVE", f"Appointment is {appt['status']}, not BOOKED.")
        messages.append(await _wa_message(patient_id, session.session_id, "PATIENT", "✅ Confirm visit"))
        session.active_appointment_id = appt["id"]
        session.entities["visit_confirmed"] = True
        session.intent_class = "CONFIRM_VISIT"
        await save(session)
        if session.journey_state != "PRE_VISIT":
            await transition(session, "PRE_VISIT", "whatsapp:CONFIRM_VISIT")
        body = (
            f"Thank you! Your visit is confirmed.\n{appt['doctor_name']} · {pretty_date(appt['slot_time'])} · "
            f"{pretty_time(appt['slot_time'])}\nOPD Token: {appt['opd_token']} · Room {appt['room_no']}, "
            f"{appt['floor']}\n"
            + (f"Prep: {appt['prep_instructions']}\n" if appt["prep_instructions"] else "")
            + "Please arrive 15 minutes early."
        )
        messages.append(await _wa_message(patient_id, session.session_id, "HOSPITAL", body))

    elif action == "REQUEST_RESCHEDULE":
        appt = await owned_appointment()
        messages.append(await _wa_message(patient_id, session.session_id, "PATIENT", "🔁 Reschedule"))
        session.entities["pending_action"] = "RESCHEDULE"
        session.intent_class = "RESCHEDULE"
        session.active_appointment_id = appt["id"]
        await save(session)
        try:
            avail = await service.check_availability(doctor_id=appt["doctor_id"], date=appt["slot_time"][:10])
            opts = [s["display"] for d in avail["doctors"] for s in d["open_slots"]][:4]
            result["open_slots"] = opts
            body = (
                f"Sure — {appt['doctor_name']} has these open times on {pretty_date(appt['slot_time'])}: "
                f"{', '.join(opts) if opts else 'none right now'}.\n"
                "Reply with a time here, or just tell our voice assistant when you call — it will remember."
            )
        except HMSError as e:
            result["hms_error"] = e.code
            body = ("We can't reach the scheduling system right now, so we won't guess a time. "
                    "Your request is saved — our voice assistant or front desk will complete it.")
        messages.append(await _wa_message(patient_id, session.session_id, "HOSPITAL", body))

    elif action == "UPLOAD_REPORT":
        file_name = str(payload.get("file_name") or "report.pdf")[:120]
        messages.append(await _wa_message(patient_id, session.session_id, "PATIENT", f"📎 {file_name}"))
        session.entities.setdefault("uploaded_reports", []).append({"file_name": file_name, "at": now_iso()})
        session.intent_class = "UPLOAD_REPORT"
        await save(session)
        p = await patient_brief(patient_id)
        body = (f"Received {file_name}. It has been attached to your record ({p['mrn']}) for your doctor to review "
                "at your visit. Our team does not interpret reports over chat.")
        messages.append(await _wa_message(patient_id, session.session_id, "HOSPITAL", body))

    elif action == "ACCEPT_WAITLIST_OFFER":
        async with get_conn() as conn:
            offer = await fetch_one(
                conn, "SELECT * FROM waitlist WHERE patient_id = ? AND status = 'OFFERED' "
                "AND (? IS NULL OR id = ?) ORDER BY created_at LIMIT 1",
                (patient_id, payload.get("waitlist_id"), payload.get("waitlist_id")),
            )
        if not offer:
            raise HMSError(409, "NO_OPEN_OFFER", "There is no open waitlist offer for this patient.")
        messages.append(await _wa_message(patient_id, session.session_id, "PATIENT", "👍 Accept"))
        booking = await service.book_appointment(
            patient_id, slot_id=offer["offered_slot_id"], reason=f"{offer['department']} consultation (waitlist)",
            idempotency_key=f"waitlist:{offer['id']}", session_id=session.session_id, channel="WHATSAPP",
        )
        result["appointment"] = booking["appointment"]
        session.active_appointment_id = booking["appointment"]["id"]
        session.intent_class = "ACCEPT_WAITLIST_OFFER"
        await refresh(session, "whatsapp:ACCEPT_WAITLIST_OFFER")
        await save(session)
        if booking.get("whatsapp_message_id"):
            messages += await get_whatsapp_messages([booking["whatsapp_message_id"]])

    elif action == "CANCEL_APPOINTMENT":
        appt = await owned_appointment()
        if appt["status"] != "BOOKED":
            raise HMSError(409, "APPOINTMENT_NOT_ACTIVE", f"Appointment is {appt['status']}, not BOOKED.")
        messages.append(await _wa_message(patient_id, session.session_id, "PATIENT", "❌ Cancel appointment"))
        res = await service.cancel_appointment(
            appt["id"], patient_id=patient_id, reason="whatsapp_cancel", session_id=session.session_id,
        )
        session.active_appointment_id = None
        session.intent_class = "CANCEL"
        session.entities.pop("pending_action", None)
        session.entities.pop("pending_offer", None)
        await save(session)
        result["appointment"] = res["appointment"]
        result["waitlist_backfill"] = res.get("waitlist_backfill")
        if res.get("whatsapp_message_id"):
            messages += await get_whatsapp_messages([res["whatsapp_message_id"]])

    elif action == "DECLINE_WAITLIST_OFFER":
        decl = await service.decline_waitlist_offer(
            patient_id, waitlist_id=payload.get("waitlist_id"), session_id=session.session_id,
        )
        messages.append(await _wa_message(patient_id, session.session_id, "PATIENT", "👎 Decline offer"))
        session.intent_class = "DECLINE_WAITLIST_OFFER"
        await save(session)
        result["waitlist_id"] = decl["waitlist_id"]
        result["waitlist_backfill"] = decl.get("waitlist_backfill")
        messages.append(await _wa_message(
            patient_id, session.session_id, "HOSPITAL",
            "Got it — we've released that slot for another patient. Let us know anytime if you need a new appointment.",
        ))

    elif action == "BOOK_FOLLOWUP":
        messages.append(await _wa_message(patient_id, session.session_id, "PATIENT", "📅 Book follow-up"))
        lab_ids = [str(x) for x in (payload.get("lab_report_ids") or []) if x]
        prior_appt = await appointment_brief(appointment_id or session.active_appointment_id)
        try:
            avail = await service.check_availability(
                doctor_id=prior_appt["doctor_id"] if prior_appt else None,
                dept=None if prior_appt else "General Medicine",
            )
            slots = [s for d in avail.get("doctors", []) for s in d.get("open_slots", [])]
            if not slots:
                avail = await service.check_availability()
                slots = [s for d in avail.get("doctors", []) for s in d.get("open_slots", [])]
            if not slots:
                session.entities["pending_action"] = "BOOK"
                session.intent_class = "BOOK_FOLLOWUP"
                await save(session)
                messages.append(await _wa_message(
                    patient_id, session.session_id, "HOSPITAL",
                    "No open follow-up slots are available right now. Please reply with your preferred time or call our front desk.",
                ))
            else:
                chosen = slots[0]
                lab_key = "_".join(sorted(lab_ids)) if lab_ids else chosen["slot_id"]
                booking = await service.book_appointment(
                    patient_id, slot_id=chosen["slot_id"], reason="Follow-up consultation",
                    idempotency_key=f"followup:{patient_id}:{lab_key}",
                    session_id=session.session_id, channel="WHATSAPP",
                )
                async with get_conn() as conn:
                    async with transaction(conn):
                        if lab_ids:
                            await conn.execute(
                                f"UPDATE lab_reports SET follow_up_booked = 1 WHERE patient_id = ? "
                                f"AND id IN ({','.join('?' * len(lab_ids))})",
                                (patient_id, *lab_ids),
                            )
                        else:
                            await conn.execute(
                                "UPDATE lab_reports SET follow_up_booked = 1 WHERE patient_id = ? "
                                "AND status = 'READY' AND claim_status = 'UNCLAIMED'",
                                (patient_id,),
                            )
                result["appointment"] = booking["appointment"]
                session.active_appointment_id = booking["appointment"]["id"]
                session.intent_class = "BOOK_FOLLOWUP"
                await refresh(session, "whatsapp:BOOK_FOLLOWUP")
                await save(session)
                if booking.get("whatsapp_message_id"):
                    messages += await get_whatsapp_messages([booking["whatsapp_message_id"]])
        except HMSError as e:
            result["hms_error"] = e.code
            session.entities["pending_action"] = "BOOK"
            session.intent_class = "BOOK_FOLLOWUP"
            await save(session)
            messages.append(await _wa_message(
                patient_id, session.session_id, "HOSPITAL",
                "We can't reach the scheduling system right now, so we won't guess a follow-up slot. "
                "Your request is saved — our voice assistant or front desk will complete it.",
            ))

    await pii_masker.write_audit_log(
        session.session_id, "WHATSAPP_ACTION", "patient",
        {"action": action, "patient_id": patient_id, "previous_channel": prev_channel,
         "journey_state": session.journey_state, "result": result},
    )
    return {"status": "OK", "action": action, "session_id": session.session_id,
            "previous_state": previous_state, "journey_state": session.journey_state, "session": session.public(), "messages": messages, **result}
