"""`/api/eval/*`: one-click 50-scenario suite for the Supervisor Console's Eval tab."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter
from pydantic import BaseModel, Field

from eval import runner
from hms.common import HMSError
from voice import supervisor

router = APIRouter(prefix="/api/eval", tags=["eval"])

_LOCK = asyncio.Lock()
LATEST: dict | None = None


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


@router.get("/report/latest")
async def latest_report():
    if LATEST is None:
        raise HMSError(404, "NO_EVAL_RUN", "No evaluation has been run since the server started.")
    return LATEST
