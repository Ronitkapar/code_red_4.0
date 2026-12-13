"""Supervisor live feed: /ws/supervisor + an in-process broadcast hub.

Every event passes through `pii_masker.mask_payload` inside `SupervisorHub.broadcast()` (single
choke point, D-07), so no raw phone / Aadhaar / ABHA can reach a console even if a producer forgets.

Envelope: {type, seq, ts, session_id, data}
Types: TRANSCRIPT_TURN, STATE_TRANSITION, TOOL_CALL, ESCALATION_ALERT, WHATSAPP_SYNC,
       WAITLIST_BACKFILL, LATENCY_METRIC, ESCALATION_UPDATE, OPD_UPDATE, DEMO_RESET  (+ HELLO on connect, pong)
"""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
from collections import deque
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

import config
from hms.common import now_iso
from safety import pii_masker

router = APIRouter(tags=["supervisor"])

EVENT_TYPES = ("TRANSCRIPT_TURN", "STATE_TRANSITION", "TOOL_CALL", "ESCALATION_ALERT", "WHATSAPP_SYNC",
               "WAITLIST_BACKFILL", "LATENCY_METRIC",
               # Stage 5 console events
               "ESCALATION_UPDATE", "OPD_UPDATE", "DEMO_RESET",
               # Stage 6 eval suite (EVAL_PROGRESS is live-only: never kept in the replay buffer)
               "EVAL_PROGRESS", "EVAL_COMPLETED")


class SupervisorHub:
    def __init__(self) -> None:
        self._queues: dict[int, asyncio.Queue] = {}
        self._ids = itertools.count(1)
        self._seq = itertools.count(1)
        self.recent: deque = deque(maxlen=config.SUPERVISOR_REPLAY)
        self.dropped = 0

    def reset(self) -> None:
        self._queues.clear()
        self._seq = itertools.count(1)
        self.recent.clear()
        self.dropped = 0

    @property
    def client_count(self) -> int:
        return len(self._queues)

    def register(self) -> tuple[int, asyncio.Queue]:
        cid = next(self._ids)
        q: asyncio.Queue = asyncio.Queue(maxsize=config.SUPERVISOR_QUEUE_MAX)
        self._queues[cid] = q
        return cid, q

    def unregister(self, cid: int) -> None:
        self._queues.pop(cid, None)

    def broadcast(self, event_type: str, session_id: str | None, data: Any, *, remember: bool = True) -> dict:
        """Mask, stamp, remember and fan out. Never blocks: a full client queue drops its oldest event.

        `remember=False` skips the replay buffer (high-volume transient events such as eval progress must not
        push live-call history out of the HELLO replay)."""
        event = pii_masker.mask_payload({
            "type": event_type, "seq": next(self._seq), "ts": now_iso(),
            "session_id": session_id, "data": data,
        })
        if remember:
            self.recent.append(event)
        for q in list(self._queues.values()):
            if q.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()
                    self.dropped += 1
            q.put_nowait(event)
        return event


hub = SupervisorHub()


# --------------------------------------------------------------------------- event mapping

def _safety_brief(decision: dict | None) -> dict | None:
    if not decision:
        return None
    return {k: decision.get(k) for k in ("action", "gate_triggered", "urgency", "reason", "category")}


def publish_user_turn(result: dict, *, user_text: str, channel: str, stt_confidence: float | None) -> None:
    hub.broadcast("TRANSCRIPT_TURN", result["session_id"], {
        "role": "USER", "text": user_text, "channel": channel, "stt_confidence": stt_confidence,
        "language": result.get("language"), "safety": _safety_brief(result.get("safety_decision")),
    })


def publish_agent_turn(session_id: str, *, turn_id: str | None, text: str, channel: str, status: str,
                       language: str | None = None, engine: str | None = None, guard: str | None = None,
                       citations: list | None = None, dropped_chars: int = 0) -> None:
    hub.broadcast("TRANSCRIPT_TURN", session_id, {
        "role": "AGENT", "turn_id": turn_id, "text": text, "channel": channel, "status": status,
        "language": language, "engine": engine, "guard": guard,
        "citations": [c.get("doc_id") for c in citations or []], "dropped_chars": dropped_chars,
    })


def publish_latency(session_id: str, latency: dict, *, turn_id: str | None = None, channel: str = "VOICE") -> None:
    hub.broadcast("LATENCY_METRIC", session_id, {"turn_id": turn_id, "channel": channel, **latency})


def publish_turn(result: dict, *, user_text: str, channel: str, stt_confidence: float | None = None,
                 turn_id: str | None = None, agent_status: str = "COMMITTED",
                 latency: dict | None = None) -> None:
    """Map one handle_turn() result to supervisor events (USER turn first, AGENT turn and latency last).
    The voice gateway passes agent_status="SPEAKING" and latency=None (latency follows TTS first byte)."""
    sid = result["session_id"]
    publish_user_turn(result, user_text=user_text, channel=channel, stt_confidence=stt_confidence)
    for rec in result.get("tool_calls") or []:
        hub.broadcast("TOOL_CALL", sid, {k: rec.get(k) for k in
                                         ("tool", "args", "status", "attempts", "latency_ms", "error", "result")})
    if result.get("previous_state") and result["previous_state"] != result.get("journey_state"):
        hub.broadcast("STATE_TRANSITION", sid, {"from": result["previous_state"], "to": result["journey_state"],
                                                "trigger": f"{channel.lower()}_turn"})
    if result.get("escalation"):
        hub.broadcast("ESCALATION_ALERT", sid, result["escalation"])
    for ev in result.get("whatsapp_events") or []:
        hub.broadcast("WHATSAPP_SYNC", ev.get("session_id") or sid, ev)
        if ev.get("kind") == "WAITLIST_OFFER":
            hub.broadcast("WAITLIST_BACKFILL", sid, {
                "patient_id": ev.get("patient_id"), "message_id": ev.get("id"),
                "body": ev.get("body"), "triggered_by_session": sid,
            })
    publish_agent_turn(sid, turn_id=turn_id, text=result.get("reply_text", ""), channel=channel,
                       status=agent_status, language=result.get("language"), engine=result.get("engine"),
                       guard=result.get("guard"), citations=result.get("citations"))
    if latency is not None:
        publish_latency(sid, latency, turn_id=turn_id, channel=channel)


def publish_whatsapp_action(result: dict) -> None:
    sid = result["session_id"]
    for m in result.get("messages") or []:
        hub.broadcast("WHATSAPP_SYNC", sid, {**m, "action": result.get("action")})
    bf = result.get("waitlist_backfill")
    if bf and bf.get("whatsapp_message_id"):
        hub.broadcast("WHATSAPP_SYNC", sid, {
            "id": bf["whatsapp_message_id"],
            "patient_id": bf["patient_id"],
            "kind": "WAITLIST_OFFER",
            "for_caller": False,
        })
        hub.broadcast("WAITLIST_BACKFILL", sid, {
            "patient_id": bf["patient_id"],
            "message_id": bf["whatsapp_message_id"],
            "body": f"Waitlist slot offered to {bf.get('patient_name', 'patient')}",
            "triggered_by_session": sid,
        })
    if result.get("previous_state") and result["previous_state"] != result.get("journey_state"):
        hub.broadcast("STATE_TRANSITION", sid, {"from": result["previous_state"], "to": result["journey_state"],
                                                "trigger": f"whatsapp:{result.get('action')}"})


# --------------------------------------------------------------------------- /ws/supervisor

@router.websocket("/ws/supervisor")
async def supervisor_ws(ws: WebSocket):
    await ws.accept()
    cid, queue = hub.register()
    send_lock = asyncio.Lock()

    async def send(obj: dict) -> None:
        async with send_lock:
            await ws.send_json(obj)

    async def pump() -> None:
        while True:
            await send(await queue.get())

    async def listen() -> None:
        while True:
            msg = (await ws.receive_text()).strip()
            try:
                kind = (json.loads(msg) or {}).get("type") if msg.startswith("{") else msg.lower()
            except ValueError:
                kind = None
            if kind == "ping":
                await send({"type": "pong"})

    try:
        await send({"type": "HELLO", "event_types": list(EVENT_TYPES), "recent": list(hub.recent)})
        tasks = [asyncio.create_task(pump()), asyncio.create_task(listen())]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in pending:
            t.cancel()
        for t in pending:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        for t in done:
            exc = t.exception()
            if exc and not isinstance(exc, (WebSocketDisconnect, RuntimeError)):
                raise exc
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(cid)
