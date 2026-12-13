"""Deterministic demo seed loader + reset service (docs/SEED_DATA.md).

Run from backend/:  python3 -m seed
API:                POST /api/admin/seed/reset
"""
from __future__ import annotations

import asyncio
import json
import time

import config
from db import drop_all, fetch_one, get_conn, init_schema, transaction
from hms.common import mask_phone

D = config.SEED_DATE  # "tomorrow" in the demo

# Fixed timestamps so two resets produce byte-identical rows.
T_SEEDED = "2026-11-28T10:00:00+05:30"

DOCTORS = [
    ("doc_sharma", "Dr. Arvind Sharma", "Cardiology", "OPD-204"),
    ("doc_rao", "Dr. Meera Rao", "Cardiology", "OPD-206"),
    ("doc_nair", "Dr. Kavitha Nair", "General Medicine", "OPD-102"),
    ("doc_patel", "Dr. Rohan Patel", "Orthopedics", "OPD-301"),
    ("doc_iyer", "Dr. Lakshmi Iyer", "Diagnostics / Pathology", "Lab-G01"),
]

SLOT_TIMES = {
    "doc_sharma": ["09:30", "10:00", "11:30", "12:00", "16:00"],
    "doc_rao": ["10:00", "10:30", "11:30"],
    "doc_nair": ["09:30", "10:30", "15:00"],
    "doc_patel": ["11:00", "14:30"],
}

PATIENTS = [
    ("pat_anita", "MRN-2026-0101", "Anita Kulkarni", 52, "+919845011223", "91-4421-8890-1122", "Star Health TPA"),
    ("pat_suresh", "MRN-2026-0102", "Suresh Gowda", 61, "+919845022334", "91-5510-3321-7788", "Self-Pay"),
    ("pat_priya", "MRN-2026-0103", "Priya Menon", 38, "+919845033445", None, "HDFC Ergo TPA"),
    ("pat_vikram", "MRN-2026-0104", "Vikram Singh", 47, "+919845044556", "91-7789-2211-9044", "Self-Pay"),
]

LIPID_PREP = (
    "Fasting Lipid Profile: 10–12 hrs fasting, plain water allowed, avoid morning tea/coffee. [KB-PREP-01]"
)

# (id, patient, doctor, HH:MM, token, reason, prep)
APPOINTMENTS = [
    ("appt_anita_01", "pat_anita", "doc_sharma", "10:00", "OPD-C10", "Cardiology follow-up", LIPID_PREP),
    ("appt_suresh_01", "pat_suresh", "doc_rao", "10:00", "OPD-C11", "Cardiology consultation", None),
]

# Next token number per department prefix. C starts at 12 so the Journey-1 booking gets OPD-C12.
OPD_COUNTERS = {"C": 12, "G": 10, "O": 10, "D": 10}

WAITLIST = [
    # Priya waits for a Cardiology morning slot with Dr. Sharma -> offered Anita's freed 10:00.
    ("wl_priya_01", "pat_priya", "Cardiology", "doc_sharma", "09:00-12:00", 1, "WAITING", "2026-11-29T18:30:00+05:30"),
]

LAB_REPORTS = [
    ("lab_anita_lipid", "pat_anita", "Fasting Lipid Profile", "READY", "2026-11-30T09:00:00+05:30", "UNCLAIMED", 0),
    ("lab_vikram_hba1c", "pat_vikram", "HbA1c", "READY", "2026-11-26T11:00:00+05:30", "UNCLAIMED", 0),
    ("lab_vikram_thyroid", "pat_vikram", "Thyroid Profile (TSH/T3/T4)", "READY", "2026-11-26T11:00:00+05:30", "UNCLAIMED", 0),
]

BILLING = [
    ("bill_anita_01", "pat_anita", "INV-2026-11-0451", 1850, "APPROVED", 0),
    ("bill_suresh_01", "pat_suresh", "INV-2026-11-0452", 900, "NOT_APPLICABLE", 900),
    ("bill_priya_01", "pat_priya", "INV-2026-11-0453", 1200, "PENDING_PREAUTH", 1200),
    ("bill_vikram_01", "pat_vikram", "INV-2026-11-0454", 1450, "NOT_APPLICABLE", 650),
]

ANITA_SESSION = "sess_anita_prev"
ANITA_WHATSAPP = (
    "✅ Appointment confirmed\n"
    "Dr. Arvind Sharma (Cardiology)\n"
    "Tue, 1 Dec 2026 · 10:00 AM\n"
    "OPD Token: OPD-C10\n"
    "Room OPD-204, 2nd Floor\n"
    f"Prep: {LIPID_PREP}"
)


def load_kb() -> list[dict]:
    with open(config.KB_PATH, encoding="utf-8") as f:
        return json.load(f)["entries"]


async def _insert_all(conn) -> None:
    await conn.executemany(
        "INSERT INTO doctors (id, name, department, room_no, delay_mins, status) VALUES (?,?,?,?,0,'AVAILABLE')",
        DOCTORS,
    )
    await conn.executemany(
        "INSERT INTO patients (id, mrn, name, age, phone, abha_id, payer_type, created_at) VALUES (?,?,?,?,?,?,?,?)",
        [(*p, T_SEEDED) for p in PATIENTS],
    )

    booked = {(a[2], a[3]): a[0] for a in APPOINTMENTS}
    slot_rows = []
    for doctor_id, times in SLOT_TIMES.items():
        for t in times:
            appt_id = booked.get((doctor_id, t))
            slot_rows.append(
                (
                    f"slot_{doctor_id.removeprefix('doc_')}_{t.replace(':', '')}",
                    doctor_id,
                    f"{D}T{t}",
                    "BOOKED" if appt_id else "OPEN",
                    appt_id,
                )
            )
    await conn.executemany(
        "INSERT INTO slots (id, doctor_id, slot_time, status, appointment_id) VALUES (?,?,?,?,?)", slot_rows
    )
    # Historical no-show slot + appointment (prior day, keeps tomorrow's open slots unchanged).
    await conn.execute(
        "INSERT INTO slots (id, doctor_id, slot_time, status, appointment_id) VALUES (?,?,?,?,?)",
        ("slot_patel_20261130_1100", "doc_patel", "2026-11-30T11:00", "BOOKED", "appt_priya_noshow_01"),
    )

    await conn.executemany(
        "INSERT INTO appointments (id, patient_id, doctor_id, slot_id, opd_token, status, reason, "
        "prep_instructions, idempotency_key, created_at) VALUES (?,?,?,?,?,'BOOKED',?,?,NULL,?)",
        [
            (aid, pid, did, f"slot_{did.removeprefix('doc_')}_{t.replace(':', '')}", tok, reason, prep, T_SEEDED)
            for aid, pid, did, t, tok, reason, prep in APPOINTMENTS
        ],
    )
    await conn.execute(
        "INSERT INTO appointments (id, patient_id, doctor_id, slot_id, opd_token, status, reason, "
        "prep_instructions, idempotency_key, created_at) VALUES (?,?,?,?,?,'NO_SHOW',?,NULL,NULL,?)",
        ("appt_priya_noshow_01", "pat_priya", "doc_patel", "slot_patel_20261130_1100",
         "OPD-O09", "Orthopedics follow-up", T_SEEDED),
    )
    await conn.executemany(
        "INSERT INTO opd_counters (dept_prefix, next_no) VALUES (?,?)", list(OPD_COUNTERS.items())
    )
    await conn.executemany(
        "INSERT INTO waitlist (id, patient_id, department, doctor_id, preferred_window, priority, status, "
        "offered_slot_id, created_at) VALUES (?,?,?,?,?,?,?,NULL,?)",
        WAITLIST,
    )
    await conn.executemany(
        "INSERT INTO lab_reports (id, patient_id, test_name, status, ready_at, claim_status, follow_up_booked) "
        "VALUES (?,?,?,?,?,?,?)",
        LAB_REPORTS,
    )
    await conn.executemany(
        "INSERT INTO billing (id, patient_id, invoice_no, amount_inr, tpa_status, balance_inr) VALUES (?,?,?,?,?,?)",
        BILLING,
    )

    # Anita's prior journey + WhatsApp confirmation (Demo Scene 2: zero-amnesia continuity).
    await conn.execute(
        "INSERT INTO journey_sessions (session_id, patient_id, phone_masked, language_mode, journey_state, "
        "intent_class, active_appointment_id, extracted_entities_json, last_channel, escalation_status, "
        "low_confidence_streak, phi_verified, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            ANITA_SESSION,
            "pat_anita",
            mask_phone("+919845011223"),
            "hinglish",
            "BOOKED",
            "BOOK_APPOINTMENT",
            "appt_anita_01",
            json.dumps({"department": "Cardiology", "doctor_id": "doc_sharma", "test": "Fasting Lipid Profile"}),
            "WHATSAPP",
            "NONE",
            0,
            1,
            T_SEEDED,
        ),
    )
    await conn.execute(
        "INSERT INTO whatsapp_messages (id, patient_id, session_id, sender, body, action_buttons_json, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            "wa_anita_confirm_01",
            "pat_anita",
            ANITA_SESSION,
            "HOSPITAL",
            ANITA_WHATSAPP,
            json.dumps(
                [
                    {"id": "confirm", "label": "Confirm", "payload": {"appointment_id": "appt_anita_01"}},
                    {"id": "reschedule", "label": "Reschedule", "payload": {"appointment_id": "appt_anita_01"}},
                    {"id": "cancel", "label": "Cancel", "payload": {"appointment_id": "appt_anita_01"}},
                ]
            ),
            T_SEEDED,
        ),
    )


COUNT_TABLES = [
    "doctors", "slots", "patients", "appointments", "waitlist", "lab_reports",
    "billing", "journey_sessions", "whatsapp_messages", "escalations", "audit_logs",
]


async def table_counts(conn) -> dict[str, int]:
    counts = {}
    for t in COUNT_TABLES:
        row = await fetch_one(conn, f"SELECT COUNT(*) AS n FROM {t}")
        counts[t] = row["n"]
    return counts


async def reset_and_seed() -> dict:
    """Wipe every table and reload the deterministic demo hospital in one transaction."""
    started = time.perf_counter()
    kb = load_kb()
    async with get_conn() as conn:
        async with transaction(conn):
            await drop_all(conn)
            await init_schema(conn)
            await _insert_all(conn)
        counts = await table_counts(conn)
    config.reset_faults()
    counts["kb_entries"] = len(kb)
    return {"status": "RESET_OK", "counts": counts, "elapsed_ms": round((time.perf_counter() - started) * 1000, 1)}


async def ensure_seeded() -> None:
    """On app startup: create schema and seed only if the DB is empty."""
    async with get_conn() as conn:
        await init_schema(conn)
        row = await fetch_one(conn, "SELECT COUNT(*) AS n FROM doctors")
    if row["n"] == 0:
        await reset_and_seed()


if __name__ == "__main__":
    result = asyncio.run(reset_and_seed())
    print(f"Seeded {config.db_path()} in {result['elapsed_ms']} ms")
    for table, n in result["counts"].items():
        print(f"  {table:<18} {n}")
