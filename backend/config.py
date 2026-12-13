"""Environment variables, paths and in-memory demo feature flags."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import AsyncIterator, Iterator
from weakref import WeakKeyDictionary

import asyncio
import httpx

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
DATA_DIR = BACKEND_DIR / "data"

load_dotenv(BACKEND_DIR / ".env")

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# Demo calendar: seed data is fixed to "tomorrow" = 2026-12-01 so every demo is identical.
SEED_DATE = "2026-12-01"

KB_PATH = DATA_DIR / "hospital_kb.json"
DEMO_SCRIPT_PATH = DATA_DIR / "demo_script.json"  # Stage 5 caller presets + quick utterances

FRONTEND_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]


# Per-task overrides (Stage 6): the eval runner works on its own temp DB + fault flags inside the live
# server without touching the demo DB or the toggles a judge-facing call is using. ContextVars are copied
# into each asyncio task, so only the eval task (and what it awaits) sees them.
_DB_OVERRIDE: ContextVar[Path | None] = ContextVar("db_override", default=None)
_FAULTS_OVERRIDE: ContextVar[dict | None] = ContextVar("faults_override", default=None)


def db_path() -> Path:
    """Resolve the SQLite file from DATABASE_URL (relative paths are relative to backend/).

    Read on every call so tests can point at a temp DB via the env var. An `isolated()` override wins.
    """
    override = _DB_OVERRIDE.get()
    if override is not None:
        return override
    url = os.getenv("DATABASE_URL", "sqlite:///./data/arogyadesk.db")
    raw = url.removeprefix("sqlite:///")
    path = Path(raw)
    if not path.is_absolute():
        path = (BACKEND_DIR / path).resolve()
    return path


# Fault-injection toggles (in-memory; cleared by seed reset and process restart).
# Doctor delay is persisted in doctors.delay_mins, not here.
DEFAULT_FAULTS = {"hms_timeout": False}
FAULTS: dict = dict(DEFAULT_FAULTS)


def faults() -> dict:
    """The fault flags in effect for the current task (the eval's private copy, else the global FAULTS)."""
    override = _FAULTS_OVERRIDE.get()
    return override if override is not None else FAULTS


def reset_faults() -> None:
    f = faults()
    f.clear()
    f.update(DEFAULT_FAULTS)


@contextmanager
def isolated(path: Path) -> Iterator[None]:
    """Point db_path() and faults() at a private DB / flag set for the current context."""
    db_token = _DB_OVERRIDE.set(Path(path))
    faults_token = _FAULTS_OVERRIDE.set(dict(DEFAULT_FAULTS))
    try:
        yield
    finally:
        _FAULTS_OVERRIDE.reset(faults_token)
        _DB_OVERRIDE.reset(db_token)

# Gate 2 semantic classifier (Gemini). Unset key => local deterministic heuristic only.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
GATE2_TIMEOUT_S = float(os.getenv("GATE2_TIMEOUT_S", "4.0"))

# Stage 3 orchestrator (tool-calling LLM). Unset GEMINI_API_KEY => deterministic offline engine.
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
LLM_TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "12"))
LLM_MAX_TOOL_ROUNDS = 4
HYBRID_FAST_PATH = os.getenv("HYBRID_FAST_PATH", "false").lower() == "true"
EVAL_RETRY_429 = False
TOOL_TIMEOUT_S = float(os.getenv("TOOL_TIMEOUT_S", "2"))
HMS_RETRY_DELAY_MS = int(os.getenv("HMS_RETRY_DELAY_MS", "300"))
LOW_CONF_THRESHOLD = float(os.getenv("LOW_CONF_THRESHOLD", "0.55"))
LOW_CONF_MAX_STREAK = 2

# Stage 4 voice gateway. Unset SARVAM_API_KEY => browser Web Speech STT/TTS fallback.
SARVAM_BASE_URL = os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai").rstrip("/")
SARVAM_STT_MODEL = os.getenv("SARVAM_STT_MODEL", "saarika:v2.5")
SARVAM_TTS_MODEL = os.getenv("SARVAM_TTS_MODEL", "bulbul:v3")
SARVAM_TTS_SPEAKER = os.getenv("SARVAM_TTS_SPEAKER", "priya")
SARVAM_TTS_SAMPLE_RATE = int(os.getenv("SARVAM_TTS_SAMPLE_RATE", "16000"))
SARVAM_TTS_PACE = float(os.getenv("SARVAM_TTS_PACE", "1.02"))
SARVAM_TTS_TEMPERATURE = float(os.getenv("SARVAM_TTS_TEMPERATURE", "0.8"))
SARVAM_TIMEOUT_S = float(os.getenv("SARVAM_TIMEOUT_S", "12"))
VOICE_MAX_AUDIO_BYTES = int(os.getenv("VOICE_MAX_AUDIO_BYTES", "2000000"))
VOICE_MAX_TEXT_CHARS = 1000
SUPERVISOR_REPLAY = int(os.getenv("SUPERVISOR_REPLAY", "50"))
SUPERVISOR_QUEUE_MAX = 256

_REAL_HTTPX_ASYNC_CLIENT = httpx.AsyncClient
_LOOP_CLIENTS: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[float, httpx.AsyncClient]] = WeakKeyDictionary()


@asynccontextmanager
async def http_client(timeout: float) -> AsyncIterator[httpx.AsyncClient]:
    """Return a warm persistent AsyncClient per event loop + timeout in live mode,
    or construct via httpx.AsyncClient directly whenever tests monkeypatch httpx."""
    ctor = httpx.AsyncClient
    if ctor is not _REAL_HTTPX_ASYNC_CLIENT:
        async with ctor(timeout=timeout) as client:
            yield client
        return
    loop = asyncio.get_running_loop()
    per_loop = _LOOP_CLIENTS.setdefault(loop, {})
    client = per_loop.get(timeout)
    if client is None or client.is_closed:
        client = ctor(timeout=timeout, limits=httpx.Limits(max_connections=32, max_keepalive_connections=16))
        per_loop[timeout] = client
    yield client
