"""Shared constants and small pure helpers for the mock HMS (no DB access)."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

import config
from safety import pii_masker

IST = timezone(timedelta(hours=5, minutes=30))

# OPD token prefix per department (OPD-C12, OPD-G10, ...).
DEPT_PREFIX = {
    "Cardiology": "C",
    "General Medicine": "G",
    "Orthopedics": "O",
    "Diagnostics / Pathology": "D",
}

# Mirrors KB-DIR-01 wayfinding.
DEPT_FLOOR = {
    "Cardiology": "2nd Floor",
    "General Medicine": "1st Floor",
    "Orthopedics": "3rd Floor",
    "Diagnostics / Pathology": "Ground Floor",
}


class HMSError(Exception):
    """Tool-level error. The API layer turns it into {"error": code, "message": ...}."""

    def __init__(self, status_code: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.extra = extra


def now_iso() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def normalize_phone(raw: str) -> str:
    """'9845011223', '919845011223', '+91 98450-11223' -> '+919845011223'."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"+91{digits[1:]}"
    raise HMSError(422, "INVALID_PHONE", "Phone must be a 10-digit Indian mobile number.")


def mask_phone(phone: str) -> str:
    """'+919845011223' -> '+91-XXXXXX1223' (delegates to the DPDP masker)."""
    return pii_masker.mask_phone(phone)


def normalize_slot_time(value: str, date: str | None = None) -> str:
    """'11:30' -> '2026-12-01T11:30'; full ISO strings pass through (trimmed to minutes)."""
    value = value.strip()
    if re.fullmatch(r"\d{1,2}:\d{2}", value):
        hh, mm = value.split(":")
        return f"{date or config.SEED_DATE}T{int(hh):02d}:{mm}"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?", value):
        return value.replace(" ", "T")[:16]
    raise HMSError(422, "INVALID_SLOT_TIME", "slot_time must be 'HH:MM' or 'YYYY-MM-DDTHH:MM'.")


def hhmm(slot_time: str) -> str:
    return slot_time[11:16]


def pretty_time(slot_time: str) -> str:
    """'2026-12-01T16:00' -> '4:00 PM'."""
    dt = datetime.fromisoformat(slot_time)
    return dt.strftime("%I:%M %p").lstrip("0")


def pretty_date(slot_time: str) -> str:
    """'2026-12-01T16:00' -> 'Tue, 1 Dec 2026'."""
    dt = datetime.fromisoformat(slot_time)
    return f"{dt.strftime('%a')}, {dt.day} {dt.strftime('%b %Y')}"


def add_minutes(slot_time: str, mins: int) -> str:
    return (datetime.fromisoformat(slot_time) + timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M")


def in_window(slot_time: str, window: str) -> bool:
    """window 'HH:MM-HH:MM' (inclusive)."""
    start, end = window.split("-")
    t = hhmm(slot_time)
    return start.strip() <= t <= end.strip()
