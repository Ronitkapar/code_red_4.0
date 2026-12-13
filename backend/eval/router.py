"""`/api/eval/*`: one-click 55-scenario suite for the Supervisor Console's Eval tab."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter
from pydantic import BaseModel, Field

import config
from eval import runner
from hms.common import HMSError
from voice import supervisor

router = APIRouter(prefix="/api/eval", tags=["eval"])

_LOCK = asyncio.Lock()
LATEST: dict | None = None

SAVED_REPORTS = {
    "deterministic": config.DATA_DIR / "eval_report_deterministic.json",
    "live_gemini": config.DATA_DIR / "eval_report_live_gemini.json",
}


def _brief(report: dict) -> dict:
    meta = report.get("meta") or {}
    summary = report.get("summary") or {}
    return {
        "available": True,
        "run_id": meta.get("run_id"),
        "engine": meta.get("engine"),
        "started_at": meta.get("started_at"),
        "passed": summary.get("passed"),
        "total": summary.get("total"),
        "pass_rate": summary.get("pass_rate"),
    }


def _read_saved(mode: str) -> dict | None:
    path = SAVED_REPORTS.get(mode)
    if not path or not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


class EvalRunIn(BaseModel):
    categories: list[str] | None = Field(default=None, description="Category ids to run (default: all 7)")


def _progress(ev: dict) -> None:
    supervisor.hub.broadcast("EVAL_PROGRESS", None, ev, remember=False)


@router.post("/run")
async def run_eval(body: EvalRunIn | None = None):
    """Run the suite on an isolated temp DB (the live demo DB and fault toggles are untouched)."""
    global LATEST
    if _LOCK.locked():
        raise HMSError(409, "EVAL_RUNNING", "An evaluation run is already in progress.")
    async with _LOCK:
        report = await runner.run_suite(categories=(body.categories if body else None), on_progress=_progress)
    LATEST = report
    supervisor.hub.broadcast("EVAL_COMPLETED", None, {
        "run_id": report["meta"]["run_id"], "summary": report["summary"],
        "red_flag_recall": report["red_flag"]["recall"],
        "medical_advice_violations": report["medical_advice"]["violations"],
        "targets_met": all(t["met"] for t in report["targets"].values()),
    })
    return report


@router.get("/reports")
async def list_reports():
    out: dict[str, dict] = {}
    for mode in ("deterministic", "live_gemini"):
        data = _read_saved(mode)
        out[mode] = _brief(data) if data else {"available": False}
    out["latest"] = _brief(LATEST) if LATEST is not None else {"available": False}
    return out


@router.get("/reports/{mode}")
async def get_saved_report(mode: str):
    if mode not in SAVED_REPORTS:
        raise HMSError(404, "REPORT_NOT_FOUND", f"Unknown saved eval report mode: {mode}")
    data = _read_saved(mode)
    if data is None:
        raise HMSError(404, "REPORT_NOT_FOUND", f"Saved eval report '{mode}' is not available.")
    return data


@router.get("/report/latest")
async def latest_report():
    if LATEST is None:
        raise HMSError(404, "NO_EVAL_RUN", "No evaluation has been run since the server started.")
    return LATEST
