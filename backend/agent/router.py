"""REST surface for the orchestrator and the WhatsApp companion (/api/chat, /api/whatsapp, /api/sessions)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from agent import orchestrator
from agent import state_machine as sm
from hms import service
from hms.common import HMSError
from voice import supervisor

router = APIRouter(tags=["agent"])


class ChatTurnIn(BaseModel):
    session_id: str | None = Field(default=None, max_length=80)
    text: str = Field(min_length=1, max_length=1000)
    channel: Literal["VOICE", "WHATSAPP"] = "VOICE"
    stt_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    caller_phone: str | None = Field(default=None, max_length=20, description="Caller ID (E.164 or 10 digits)")


class WhatsAppActionIn(BaseModel):
    action: Literal[
        "CONFIRM_VISIT",
        "REQUEST_RESCHEDULE",
        "UPLOAD_REPORT",
        "ACCEPT_WAITLIST_OFFER",
        "CANCEL_APPOINTMENT",
        "DECLINE_WAITLIST_OFFER",
        "BOOK_FOLLOWUP",
    ]
    patient_id: str | None = None
    session_id: str | None = None
    appointment_id: str | None = None
    payload: dict | None = None


@router.post("/api/chat/turn")
async def chat_turn(body: ChatTurnIn):
    result = await orchestrator.handle_turn(body.session_id, body.text, body.channel, body.stt_confidence,
                                            caller_phone=body.caller_phone)
    supervisor.publish_turn(result, user_text=body.text, channel=body.channel, stt_confidence=body.stt_confidence,
                            latency=result["latency_breakdown_ms"])
    return result


@router.post("/api/whatsapp/action")
async def whatsapp_action(body: WhatsAppActionIn):
    result = await sm.apply_whatsapp_action(body.action, patient_id=body.patient_id, session_id=body.session_id,
                                            appointment_id=body.appointment_id, payload=body.payload)
    supervisor.publish_whatsapp_action(result)
    return result


@router.get("/api/whatsapp/messages")
async def whatsapp_messages(patient_id: str, limit: int = 50):
    return await service.whatsapp_messages(patient_id, min(max(limit, 1), 200))


@router.get("/api/sessions/{session_id}")
async def get_session(session_id: str, turns: int = 20):
    s = await sm.load(session_id)
    if not s:
        raise HMSError(404, "SESSION_NOT_FOUND", f"No journey session '{session_id}'.")
    return {"session": s.public(), "turns": await sm.recent_turns(session_id, min(max(turns, 1), 100))}
