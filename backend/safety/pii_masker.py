"""DPDP PII masking + append-only audit logger.

Deterministic regex redaction (no AI) applied to transcripts, supervisor
broadcasts, escalation cards and every `audit_logs` row:

    Indian mobile   +91 98450 11223      -> +91-XXXXXX1223
    Aadhaar         2345 6789 0123       -> XXXX-XXXX-0123
    ABHA number     91-4421-8890-1122    -> XX-XXXX-XXXX-1122
    ABHA address    anita.k@abdm         -> XXXX@abdm

Names are deliberately kept (staff need them on the handoff card).
"""
from __future__ import annotations

import json
import re
from typing import Any

# Devanagari digits -> ASCII so "९८४५०११२२३" is caught too.
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

_SEP = r"[ \-]?"  # at most one space / hyphen between digit groups

# ABHA number: 14 digits, usually 2-4-4-4.
_ABHA_RE = re.compile(rf"(?<![\w])(\d{{2}}){_SEP}(\d{{4}}){_SEP}(\d{{4}}){_SEP}(\d{{4}})(?![\w])")
# ABHA address (PHR id): name@abdm / name@sbx.
_ABHA_ADDR_RE = re.compile(r"\b[\w.\-]+@(abdm|sbx)\b", re.IGNORECASE)
# Aadhaar: 12 digits starting 2-9, grouped 4-4-4 with a separator.
_AADHAAR_GROUPED_RE = re.compile(r"(?<![\w])([2-9]\d{3})[ \-](\d{4})[ \-](\d{4})(?![\w])")
# Indian mobile: optional +91 / 91 / 0 prefix, then 10 digits starting 6-9 (separators allowed).
_PHONE_RE = re.compile(
    r"(?<![\w+])(?:\+\s?91[ \-]?|91[ \-]|0)?([6-9](?:[ \-]?\d){9})(?![\w])"
)
# Bare 12-digit run: phone if it looks like 91 + mobile, otherwise Aadhaar.
_TWELVE_RE = re.compile(r"(?<![\w+])(\d{12})(?![\w])")

# Keys whose values are always fully treated as PII, whatever their shape.
_SENSITIVE_KEYS = {"phone", "mobile", "phone_number", "abha", "abha_id", "aadhaar", "aadhaar_no", "caller_phone"}


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def mask_phone(phone: str) -> str:
    """Any phone representation -> '+91-XXXXXX' + last 4 digits."""
    d = _digits((phone or "").translate(_DEVANAGARI_DIGITS))
    return f"+91-XXXXXX{d[-4:]}" if len(d) >= 4 else "+91-XXXXXXXXXX"


def mask_aadhaar(value: str) -> str:
    d = _digits(value)
    return f"XXXX-XXXX-{d[-4:]}" if len(d) >= 4 else "XXXX-XXXX-XXXX"


def mask_abha(value: str) -> str:
    d = _digits(value)
    return f"XX-XXXX-XXXX-{d[-4:]}" if len(d) >= 4 else "XX-XXXX-XXXX-XXXX"


def _twelve(m: re.Match) -> str:
    d = m.group(1)
    if d.startswith("91") and d[2] in "6789":
        return mask_phone(d)
    return mask_aadhaar(d)


def mask_text(text: str | None) -> str | None:
    """Redact phone / Aadhaar / ABHA from free text. Idempotent."""
    if not text:
        return text
    out = text.translate(_DEVANAGARI_DIGITS)
    # Longest identifiers first so a 14-digit ABHA isn't half-eaten by the phone rule.
    out = _ABHA_RE.sub(lambda m: mask_abha(m.group(0)), out)
    out = _ABHA_ADDR_RE.sub(lambda m: f"XXXX@{m.group(1).lower()}", out)
    out = _AADHAAR_GROUPED_RE.sub(lambda m: mask_aadhaar(m.group(0)), out)
    out = _TWELVE_RE.sub(_twelve, out)
    out = _PHONE_RE.sub(lambda m: mask_phone(m.group(1)), out)
    return out


def _mask_sensitive_value(key: str, value: Any) -> Any:
    if not isinstance(value, str) or not value:
        return mask_payload(value)
    k = key.lower()
    if "abha" in k:
        return mask_abha(value) if _digits(value) else _ABHA_ADDR_RE.sub("XXXX@abdm", value)
    if "aadhaar" in k:
        return mask_aadhaar(value)
    return mask_phone(value)


def mask_payload(obj: Any) -> Any:
    """Recursively mask every string in a dict / list / tuple payload."""
    if isinstance(obj, str):
        return mask_text(obj)
    if isinstance(obj, dict):
        return {
            k: _mask_sensitive_value(k, v) if str(k).lower() in _SENSITIVE_KEYS else mask_payload(v)
            for k, v in obj.items()
        }
    if isinstance(obj, (list, tuple)):
        return [mask_payload(v) for v in obj]
    return obj


# --------------------------------------------------------------------------- audit log

async def write_audit_log(
    session_id: str | None,
    event_type: str,
    actor: str,
    payload: Any,
    latency_ms: float | None = None,
    *,
    conn=None,
) -> dict:
    """Append one masked row to `audit_logs` (the table rejects UPDATE/DELETE via triggers).

    Pass `conn` to write inside a caller's open transaction; otherwise a
    short-lived connection is used.
    """
    from db import get_conn  # local import: keeps the masker importable without a DB
    from hms.common import now_iso

    masked = mask_payload(payload)
    row = (
        session_id,
        event_type,
        actor,
        json.dumps(masked, ensure_ascii=False, default=str),
        round(latency_ms, 3) if latency_ms is not None else None,
        now_iso(),
    )
    sql = (
        "INSERT INTO audit_logs (session_id, event_type, actor, payload_masked_json, latency_ms, created_at) "
        "VALUES (?,?,?,?,?,?)"
    )
    if conn is not None:
        cur = await conn.execute(sql, row)
        log_id = cur.lastrowid
    else:
        async with get_conn() as c:
            cur = await c.execute(sql, row)  # autocommit connection: single-statement write
            log_id = cur.lastrowid
    return {
        "id": log_id,
        "session_id": session_id,
        "event_type": event_type,
        "actor": actor,
        "payload": masked,
        "latency_ms": row[4],
        "created_at": row[5],
    }

