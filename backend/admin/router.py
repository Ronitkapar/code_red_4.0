"""Demo control + console endpoints (/api/admin/*). Never blocked by the hms_timeout fault.

Every state-changing admin action is also published to the supervisor feed so all panes update live.
"""
from __future__ import annotations

import json

from fastapi import APIRouter
from pydantic import BaseModel, Field

import config
import seed
from db import fetch_one, get_conn
from hms import service
from hms.common import mask_phone
from voice import gateway, supervisor

router = APIRouter(prefix="/api/admin", tags=["admin"])


class DoctorDelayIn(BaseModel):
    doctor_id: str
    delay_mins: int = Field(ge=0, le=240)
    reason: str | None = None


class FaultsIn(BaseModel):
    hms_timeout: bool | None = None
    doctor_delay: DoctorDelayIn | None = None


class FollowupIn(BaseModel):
    type: str = Field(description="UNCLAIMED_LAB_REPORT | NO_SHOW")
    patient_id: str


class TakeoverIn(BaseModel):
    staff: str = Field(default="nurse_station", min_length=1, max_length=40)


@router.post("/seed/reset")
async def seed_reset():
    # Hang up live calls first: their pending replies must not be committed into the fresh DB.
    calls_ended = await gateway.end_all_calls("demo_reset")
    result = await seed.reset_and_seed()
    supervisor.hub.recent.clear()  # HELLO must not replay pre-reset events
    supervisor.hub.broadcast("DEMO_RESET", None, {"counts": result.get("counts"), "elapsed_ms": result.get("elapsed_ms"),
                                                  "calls_ended": calls_ended})
    return result


@router.post("/faults")
async def set_faults(body: FaultsIn):
    result = await service.set_faults(
        hms_timeout=body.hms_timeout,
        doctor_delay=body.doctor_delay.model_dump() if body.doctor_delay else None,
    )
    for a in result["affected_patients"]:
        supervisor.hub.broadcast("WHATSAPP_SYNC", None, {
            "id": a["whatsapp_message_id"], "patient_id": a["patient_id"], "kind": "DOCTOR_DELAY_ALERT",
            "appointment_id": a["appointment_id"], "expected_start": a["expected_start"],
        })
    supervisor.hub.broadcast("OPD_UPDATE", None, {
        "reason": "FAULTS_CHANGED", "faults": result["faults"], "affected_patients": result["affected_patients"],
    })
    return result


async def _latest_session(patient_id: str) -> dict | None:
    async with get_conn() as conn:
        return await fetch_one(
            conn, "SELECT session_id, journey_state FROM journey_sessions WHERE patient_id = ? "
                  "ORDER BY updated_at DESC LIMIT 1", (patient_id,))


@router.post("/followups/trigger")
async def trigger_followup(body: FollowupIn):
    before = await _latest_session(body.patient_id)
    result = await service.trigger_followup(body.type, body.patient_id)
    after = await _latest_session(body.patient_id)
    sid = after["session_id"] if after else None
    supervisor.hub.broadcast("WHATSAPP_SYNC", sid, {
        "id": result["whatsapp_message_id"], "patient_id": body.patient_id, "kind": f"FOLLOW_UP_{result['type']}",
        "body": result["body"],
    })
    prev = before["journey_state"] if before and before["session_id"] == sid else None
    if after and prev != after["journey_state"]:
        supervisor.hub.broadcast("STATE_TRANSITION", sid, {"from": prev or "NEW", "to": after["journey_state"],
                                                           "trigger": f"admin:followup_{result['type'].lower()}"})
    supervisor.hub.broadcast("OPD_UPDATE", sid, {"reason": "FOLLOW_UP_SENT", "patient_id": body.patient_id,
                                                 "type": result["type"]})
    return result


@router.post("/escalations/{escalation_id}/takeover")
async def take_over(escalation_id: str, body: TakeoverIn | None = None):
    result = await service.take_over_escalation(escalation_id, (body or TakeoverIn()).staff)
    esc = result["escalation"]
    supervisor.hub.broadcast("ESCALATION_UPDATE", esc["session_id"], {
        "escalation_id": esc["id"], "status": esc["status"], "taken_over_by": result["taken_over_by"],
        "urgency": esc["urgency"], "patient_id": esc["patient_id"],
    })
    return result


@router.get("/opd")
async def opd_snapshot():
    return await service.opd_snapshot()


@router.get("/demo/script")
async def demo_script():
    """Demo caller presets (seed data in data/demo_script.json). `phone` is the demo caller ID the voice
    client sends in its `start` frame; UIs display `phone_masked` only."""
    with open(config.DEMO_SCRIPT_PATH, encoding="utf-8") as f:
        script = json.load(f)
    for p in script.get("profiles", []):
        p["phone_masked"] = mask_phone(p["phone"])
    return script
