"""SQLite connection helpers and schema (11 core tables + OPD token counters)."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

import aiosqlite

import config

TABLES_IN_DROP_ORDER = [
    "conversation_turns",
    "audit_logs",
    "escalations",
    "whatsapp_messages",
    "journey_sessions",
    "billing",
    "lab_reports",
    "waitlist",
    "appointments",
    "slots",
    "doctors",
    "patients",
    "opd_counters",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id          TEXT PRIMARY KEY,
    mrn         TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL,
    age         INTEGER,
    phone       TEXT NOT NULL,
    abha_id     TEXT,
    payer_type  TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_patients_phone ON patients(phone);

CREATE TABLE IF NOT EXISTS doctors (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    department  TEXT NOT NULL,
    room_no     TEXT NOT NULL,
    delay_mins  INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'AVAILABLE'
);

CREATE TABLE IF NOT EXISTS slots (
    id              TEXT PRIMARY KEY,
    doctor_id       TEXT NOT NULL REFERENCES doctors(id),
    slot_time       TEXT NOT NULL,              -- ISO 'YYYY-MM-DDTHH:MM'
    status          TEXT NOT NULL DEFAULT 'OPEN', -- OPEN | BOOKED | HELD
    appointment_id  TEXT,
    UNIQUE (doctor_id, slot_time)
);

CREATE TABLE IF NOT EXISTS appointments (
    id                 TEXT PRIMARY KEY,
    patient_id         TEXT NOT NULL REFERENCES patients(id),
    doctor_id          TEXT NOT NULL REFERENCES doctors(id),
    slot_id            TEXT NOT NULL REFERENCES slots(id),
    opd_token          TEXT NOT NULL,
    status             TEXT NOT NULL DEFAULT 'BOOKED', -- BOOKED | RESCHEDULED | CANCELLED | COMPLETED | NO_SHOW
    reason             TEXT,
    prep_instructions  TEXT,
    idempotency_key    TEXT UNIQUE,
    created_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS waitlist (
    id                TEXT PRIMARY KEY,
    patient_id        TEXT NOT NULL REFERENCES patients(id),
    department        TEXT NOT NULL,
    doctor_id         TEXT REFERENCES doctors(id),  -- NULL = any doctor in department
    preferred_window  TEXT NOT NULL,                -- 'HH:MM-HH:MM'
    priority          INTEGER NOT NULL DEFAULT 1,   -- 1 = highest
    status            TEXT NOT NULL DEFAULT 'WAITING', -- WAITING | OFFERED | BOOKED | DECLINED
    offered_slot_id   TEXT REFERENCES slots(id),
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lab_reports (
    id                TEXT PRIMARY KEY,
    patient_id        TEXT NOT NULL REFERENCES patients(id),
    test_name         TEXT NOT NULL,
    status            TEXT NOT NULL,                -- PENDING | READY
    ready_at          TEXT,
    claim_status      TEXT NOT NULL DEFAULT 'UNCLAIMED', -- UNCLAIMED | CLAIMED
    follow_up_booked  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS billing (
    id          TEXT PRIMARY KEY,
    patient_id  TEXT NOT NULL REFERENCES patients(id),
    invoice_no  TEXT NOT NULL UNIQUE,
    amount_inr  INTEGER NOT NULL,
    tpa_status  TEXT NOT NULL,
    balance_inr INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS journey_sessions (
    session_id              TEXT PRIMARY KEY,
    patient_id              TEXT REFERENCES patients(id),
    phone_masked            TEXT,
    language_mode           TEXT,
    journey_state           TEXT NOT NULL DEFAULT 'NEW',
    intent_class            TEXT,
    active_appointment_id   TEXT REFERENCES appointments(id),
    extracted_entities_json TEXT NOT NULL DEFAULT '{}',
    last_channel            TEXT,
    escalation_status       TEXT NOT NULL DEFAULT 'NONE',
    low_confidence_streak   INTEGER NOT NULL DEFAULT 0,
    phi_verified            INTEGER NOT NULL DEFAULT 0,
    updated_at              TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS whatsapp_messages (
    id                  TEXT PRIMARY KEY,
    patient_id          TEXT NOT NULL REFERENCES patients(id),
    session_id          TEXT,
    sender              TEXT NOT NULL,              -- HOSPITAL | PATIENT
    body                TEXT NOT NULL,
    action_buttons_json TEXT NOT NULL DEFAULT '[]',
    created_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS escalations (
    id            TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL,
    patient_id    TEXT REFERENCES patients(id),
    urgency       TEXT NOT NULL,                    -- HIGH | CRITICAL
    reason        TEXT NOT NULL,
    summary       TEXT NOT NULL,
    entities_json TEXT NOT NULL DEFAULT '{}',
    status        TEXT NOT NULL DEFAULT 'OPEN',     -- OPEN | TAKEN_OVER | RESOLVED
    created_at    TEXT NOT NULL,
    resolved_at   TEXT
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id          TEXT,
    event_type          TEXT NOT NULL,
    actor               TEXT NOT NULL,
    payload_masked_json TEXT NOT NULL,
    latency_ms          REAL,
    created_at          TEXT NOT NULL
);

-- Stage 3: dialogue history per journey (masked). Voice barge-in commits only text_spoken here.
CREATE TABLE IF NOT EXISTS conversation_turns (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id  TEXT NOT NULL,
    role        TEXT NOT NULL,                      -- USER | AGENT
    text_masked TEXT NOT NULL,
    channel     TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_session ON conversation_turns(session_id, id);

CREATE TABLE IF NOT EXISTS opd_counters (
    dept_prefix TEXT PRIMARY KEY,
    next_no     INTEGER NOT NULL
);
"""


async def _configure(conn: aiosqlite.Connection) -> None:
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON")
    await conn.execute("PRAGMA busy_timeout = 5000")


@asynccontextmanager
async def get_conn() -> AsyncIterator[aiosqlite.Connection]:
    """Open a connection in autocommit mode; callers use explicit BEGIN IMMEDIATE for writes."""
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(path, isolation_level=None)
    try:
        await _configure(conn)
        yield conn
    finally:
        await conn.close()


@asynccontextmanager
async def transaction(conn: aiosqlite.Connection) -> AsyncIterator[aiosqlite.Connection]:
    """BEGIN IMMEDIATE write lock: serialises writers so slot locks can't race."""
    await conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        await conn.execute("ROLLBACK")
        raise
    else:
        await conn.execute("COMMIT")


# Immutable audit trail: rows can be appended but never edited or deleted.
# (DROP TABLE during seed reset is unaffected.) Kept out of SCHEMA because the
# trigger bodies contain ';'.
TRIGGERS = [
    """CREATE TRIGGER IF NOT EXISTS audit_logs_no_update BEFORE UPDATE ON audit_logs
       BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END""",
    """CREATE TRIGGER IF NOT EXISTS audit_logs_no_delete BEFORE DELETE ON audit_logs
       BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END""",
]


async def init_schema(conn: aiosqlite.Connection) -> None:
    # Statement-by-statement (not executescript) so it can run inside an open
    # transaction — executescript would implicitly COMMIT it.
    for stmt in SCHEMA.split(";"):
        if stmt.strip():
            await conn.execute(stmt)
    cols = {r["name"] for r in await fetch_all(conn, "PRAGMA table_info(escalations)")}
    if "resolved_at" not in cols:
        await conn.execute("ALTER TABLE escalations ADD COLUMN resolved_at TEXT")
    sess_cols = {r["name"] for r in await fetch_all(conn, "PRAGMA table_info(journey_sessions)")}
    if "phi_verified" not in sess_cols:
        await conn.execute("ALTER TABLE journey_sessions ADD COLUMN phi_verified INTEGER NOT NULL DEFAULT 0")
    for trigger in TRIGGERS:
        await conn.execute(trigger)


async def drop_all(conn: aiosqlite.Connection) -> None:
    for table in TABLES_IN_DROP_ORDER:
        await conn.execute(f"DROP TABLE IF EXISTS {table}")


async def fetch_one(conn: aiosqlite.Connection, sql: str, params: tuple = ()) -> dict | None:
    async with conn.execute(sql, params) as cur:
        row = await cur.fetchone()
    return dict(row) if row else None


async def fetch_all(conn: aiosqlite.Connection, sql: str, params: tuple = ()) -> list[dict]:
    async with conn.execute(sql, params) as cur:
        rows = await cur.fetchall()
    return [dict(r) for r in rows]
