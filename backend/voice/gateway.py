"""Real-time voice gateway: /ws/voice/{session_id}.

Client -> server (JSON text frames; a binary frame counts as an audio chunk):
  start            {caller_phone?, language?}     caller ID travels in a frame, never in the URL
  audio_chunk      {data: base64, mime?}          buffered per utterance (VOICE_MAX_AUDIO_BYTES cap)
  audio_end        {}                             -> server STT (Sarvam) -> turn
  final_transcript {text, confidence?, stt_ms?}   browser Web Speech / typed text -> turn
  barge_in         {turn_id?, audio_played_ms, text_spoken, text_remaining}
  playback_done    {turn_id?}
  ping | end_call

Server -> client:
  ready, started, session, transcript, agent_reply, tts_start, tts_chunk (audio) | tts_cue (browser),
  tts_end, tts_stop, barge_in_ack, latency, stt_unavailable, provider_fallback, error, pong, call_ended

The agent reply is NOT written to history when it is generated (handle_turn(commit_reply=False)).
It is committed when the caller finishes hearing it (playback_done / next turn / hang-up), or — on
barge-in — only the part actually spoken. The committed text is always a prefix of the server's own
reply, so client-supplied `text_remaining` or forged text can never enter history.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import re
import time
from dataclasses import dataclass, field

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

import config
from agent import orchestrator
from agent import state_machine as sm
from hms.common import HMSError, mask_phone
from safety import pii_masker
from voice import providers
from voice import supervisor
from voice.providers import ProviderUnavailable, TTSSegment

router = APIRouter(tags=["voice"])

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_\-:.]{1,80}$")
_BOUNDARY = set(" .,?!।;:")
PROTOCOL_VERSION = 1


# --------------------------------------------------------------------------- reconciliation

def _snap_to_word(text: str, cut: int) -> str:
    """Prefix of `text` of at most `cut` chars that ends on a whole word."""
    if cut <= 0:
        return ""
    if cut >= len(text):
        return text
    if text[cut] in _BOUNDARY or text[cut - 1] in _BOUNDARY:
        return text[:cut].rstrip()
    space = text.rfind(" ", 0, cut)
    return text[:space].rstrip() if space > 0 else ""


def reconcile_spoken(reply: str, segments: list[TTSSegment], audio_played_ms: float | None,
                     text_spoken: str | None) -> tuple[str, str]:
    """Return (committed_text, method). The result is always a word-aligned prefix of `reply`.

    1. client_text: the client's `text_spoken` if it really is a prefix of what we streamed
       (browser speechSynthesis boundary events are exact);
    2. playback_offset: otherwise walk the streamed segments' durations up to `audio_played_ms`.
    """
    norm = " ".join((reply or "").split())
    streamed_len = len(" ".join(s.text for s in segments))
    claimed = " ".join((text_spoken or "").split())
    if claimed and norm.startswith(claimed) and len(claimed) <= max(streamed_len, 0):
        return _snap_to_word(norm, len(claimed)), "client_text"

    played = max(float(audio_played_ms or 0), 0.0)
    acc_ms, offset, cut = 0.0, 0, 0
    for seg in segments:
        dur = max(float(seg.duration_ms or 0), 1.0)
        if played >= acc_ms + dur:
            cut = offset + len(seg.text)
            acc_ms += dur
            offset = cut + 1  # the joining space
            continue
        cut = offset + int(len(seg.text) * (played - acc_ms) / dur)
        break
    return _snap_to_word(norm, min(cut, streamed_len)), "playback_offset"


# --------------------------------------------------------------------------- call state

@dataclass
class PendingReply:
    turn_id: str
    session_id: str
    text: str
    language: str
    engine: str | None = None
    guard: str | None = None
    citations: list = field(default_factory=list)
    segments: list[TTSSegment] = field(default_factory=list)
    streamed_all: bool = False
    committed: bool = False
    tts_started_at: float | None = None


# Live calls, so a demo reset can hang them up before the DB they point at is wiped.
ACTIVE_CALLS: set["VoiceCall"] = set()


async def end_all_calls(reason: str) -> int:
    """Close every live voice call WITHOUT committing its pending reply (used by seed reset:
    committing after the wipe would write history rows for sessions that no longer exist)."""
    calls = list(ACTIVE_CALLS)
    for call in calls:
        await call.abort(reason)
    return len(calls)


class VoiceCall:
    def __init__(self, ws: WebSocket, session_id: str) -> None:
        self.ws = ws
        self.session_id = session_id
        self.caller_phone: str | None = None
        self.language_hint: str | None = None
        self.pending: PendingReply | None = None
        self.tts_task: asyncio.Task | None = None
        self.audio = bytearray()
        self.audio_mime: str | None = None
        self.turns = 0
        self.announced_session = False
        self._send_lock = asyncio.Lock()
        self.closed = False

    # ------------------------------------------------------------------ io
    async def send(self, obj: dict) -> None:
        if self.closed:
            return
        async with self._send_lock:
            try:
                await self.ws.send_json(obj)
            except (WebSocketDisconnect, RuntimeError):
                self.closed = True

    async def error(self, code: str, message: str) -> None:
        await self.send({"type": "error", "code": code, "message": message})

    async def run(self) -> None:
        await self.send({"type": "ready", "session_id": self.session_id, "protocol": PROTOCOL_VERSION,
                         "providers": providers.provider_names(),
                         "sarvam_stt_enabled": bool(providers.get_stt().available_stt),
                         "max_text_chars": config.VOICE_MAX_TEXT_CHARS,
                         "max_audio_bytes": config.VOICE_MAX_AUDIO_BYTES})
        try:
            while not self.closed:
                msg = await self.ws.receive()
                if msg["type"] == "websocket.disconnect":
                    break
                if msg.get("bytes") is not None:
                    await self._add_audio(msg["bytes"], None)
                    continue
                try:
                    frame = json.loads(msg.get("text") or "")
                    if not isinstance(frame, dict):
                        raise ValueError
                except ValueError:
                    await self.error("BAD_FRAME", "Frames must be JSON objects with a 'type'.")
                    continue
                if not await self._dispatch(frame):
                    break
        except WebSocketDisconnect:
            pass
        finally:
            self.closed = True
            await self._hang_up()

    async def _dispatch(self, f: dict) -> bool:
        kind = f.get("type")
        if kind == "ping":
            await self.send({"type": "pong"})
        elif kind == "start":
            await self._start(f)
        elif kind == "final_transcript":
            await self._final_transcript(f)
        elif kind == "audio_chunk":
            data = f.get("data")
            try:
                chunk = base64.b64decode(data or "", validate=True)
            except (binascii.Error, ValueError, TypeError):
                await self.error("BAD_AUDIO", "audio_chunk.data must be base64.")
                return True
            await self._add_audio(chunk, f.get("mime"))
        elif kind == "audio_end":
            await self._audio_end()
        elif kind == "barge_in":
            await self._barge_in(f)
        elif kind == "playback_done":
            await self._playback_done(f)
        elif kind == "end_call":
            await self._hang_up()
            await self.send({"type": "call_ended", "session_id": self.session_id})
            with contextlib.suppress(Exception):
                await self.ws.close()
            return False
        else:
            await self.error("UNKNOWN_TYPE", f"Unsupported frame type {kind!r}.")
        return True

    async def abort(self, reason: str) -> None:
        self.pending = None  # its journey is about to be wiped: nothing to commit
        await self._stop_tts()
        await self.send({"type": "call_ended", "session_id": self.session_id, "reason": reason})
        self.closed = True
        with contextlib.suppress(Exception):
            await self.ws.close(code=4000)

    # ------------------------------------------------------------------ frames
    async def _start(self, f: dict) -> None:
        phone = f.get("caller_phone")
        if phone is not None and (not isinstance(phone, str) or len(phone) > 20):
            await self.error("BAD_CALLER_ID", "caller_phone must be a phone number string.")
            return
        self.caller_phone = phone or None
        lang = (f.get("language") or "").lower() or None
        self.language_hint = lang if lang in providers.LANG_TO_BCP47 else None
        await self.send({"type": "started", "session_id": self.session_id,
                         "caller": mask_phone(self.caller_phone) if self.caller_phone else None})

    async def _final_transcript(self, f: dict) -> None:
        t_ready = time.perf_counter()
        text = f.get("text")
        if not isinstance(text, str) or not text.strip():
            await self.error("EMPTY_TRANSCRIPT", "final_transcript.text must be non-empty.")
            return
        if len(text) > config.VOICE_MAX_TEXT_CHARS:
            await self.error("TRANSCRIPT_TOO_LONG", f"Max {config.VOICE_MAX_TEXT_CHARS} characters.")
            return
        conf = _num(f.get("confidence"), 1.0, 0.0, 1.0)
        stt_ms = _num(f.get("stt_ms"), 0.0, 0.0, 60_000.0)
        await self._turn(text.strip(), conf, stt_ms, "browser" if f.get("stt_ms") is not None else "client_text",
                         t_ready)

    async def _add_audio(self, chunk: bytes, mime: str | None) -> None:
        if len(self.audio) + len(chunk) > config.VOICE_MAX_AUDIO_BYTES:
            self.audio.clear()
            await self.error("AUDIO_TOO_LARGE", f"Utterance exceeds {config.VOICE_MAX_AUDIO_BYTES} bytes; "
                                                "buffer cleared.")
            return
        self.audio += chunk
        if mime:
            self.audio_mime = str(mime)[:60]

    async def _audio_end(self) -> None:
        audio, mime = bytes(self.audio), self.audio_mime
        self.audio.clear()
        if not audio:
            await self.error("EMPTY_AUDIO", "No audio_chunk frames before audio_end.")
            return
        stt = providers.get_stt()
        if not stt.available_stt:
            await self.send({"type": "stt_unavailable", "reason": "NO_SERVER_STT",
                             "hint": "Use browser speech recognition and send final_transcript."})
            return
        try:
            res = await stt.transcribe(audio, mime, self.language_hint or self._session_language())
        except ProviderUnavailable as e:
            await self.send({"type": "provider_fallback", "component": "stt", "from": stt.name,
                             "to": "browser", "reason": str(e)})
            await self.send({"type": "stt_unavailable", "reason": "STT_PROVIDER_ERROR",
                             "hint": "Use browser speech recognition and send final_transcript."})
            return
        t_ready = time.perf_counter()
        await self.send({"type": "transcript", **res.to_dict()})
        if not res.text:
            # Nothing intelligible: run the turn with confidence 0 so the low-confidence policy applies.
            await self._turn("(unclear audio)", 0.0, res.latency_ms, res.provider, t_ready)
            return
        await self._turn(res.text, res.confidence, res.latency_ms, res.provider, t_ready)

    def _session_language(self) -> str | None:
        return self.pending.language if self.pending else None

    # ------------------------------------------------------------------ turn
    async def _turn(self, text: str, confidence: float, stt_ms: float, stt_provider: str, t_ready: float) -> None:
        await self._settle_pending(reason="next_turn")
        try:
            result = await orchestrator.handle_turn(self.session_id, text, "VOICE", confidence,
                                                    caller_phone=self.caller_phone, commit_reply=False)
        except HMSError as e:
            await self.error(e.code, e.message)
            return
        t_reply = time.perf_counter()
        if result["session_id"] != self.session_id or not self.announced_session:
            self.session_id = result["session_id"]
            self.announced_session = True
            await self.send({"type": "session", "session_id": self.session_id, "resumed": result["resumed"],
                             "previous_channel": result.get("previous_channel")})
        self.turns += 1
        turn_id = f"t{self.turns}"
        reply = " ".join(result["reply_text"].split())
        self.pending = PendingReply(turn_id=turn_id, session_id=self.session_id, text=reply,
                                    language=result["language"], engine=result["engine"],
                                    guard=result["guard"], citations=result["citations"])
        await self.send({
            "type": "agent_reply", "turn_id": turn_id, "text": reply, "language": result["language"],
            "journey_state": result["journey_state"], "engine": result["engine"], "guard": result["guard"],
            "citations": result["citations"],
            "safety": supervisor._safety_brief(result["safety_decision"]),
            "escalation": pii_masker.mask_payload(result["escalation"]),
            "whatsapp_events": pii_masker.mask_payload(result["whatsapp_events"]),
        })
        supervisor.publish_turn(result, user_text=text, channel="VOICE", stt_confidence=confidence,
                                turn_id=turn_id, agent_status="SPEAKING")
        self.tts_task = asyncio.create_task(
            self._speak(self.pending, result["latency_breakdown_ms"], stt_ms, stt_provider, t_ready, t_reply))

    async def _speak(self, p: PendingReply, lat: dict, stt_ms: float, stt_provider: str,
                     t_ready: float, t_reply: float) -> None:
        tts = providers.get_tts()
        p.tts_started_at = time.perf_counter()
        first_sent = False

        async def emit(seg: TTSSegment) -> None:
            nonlocal first_sent
            offset = len(" ".join(s.text for s in p.segments)) + (1 if p.segments else 0)
            p.segments.append(seg)
            base = {"turn_id": p.turn_id, "seq": len(p.segments), "text": seg.text, "char_offset": offset,
                    "duration_ms": seg.duration_ms, "lang": seg.lang, "provider": seg.provider}
            if seg.audio_b64:
                await self.send({"type": "tts_chunk", **base, "audio_b64": seg.audio_b64, "mime": seg.mime})
            else:
                await self.send({"type": "tts_cue", **base, "mode": "browser", "voice": "female"})
            if not first_sent:
                first_sent = True
                await self._send_latency(p, lat, stt_ms, stt_provider, t_ready, t_reply, seg.provider)

        try:
            await self.send({"type": "tts_start", "turn_id": p.turn_id, "provider": tts.name,
                             "lang": providers.bcp47(p.language)})
            try:
                async for seg in tts.synthesize(p.text, p.language):
                    await emit(seg)
            except ProviderUnavailable as e:
                await self.send({"type": "provider_fallback", "component": "tts", "from": tts.name,
                                 "to": "browser", "reason": str(e), "turn_id": p.turn_id})
                rest = providers.split_sentences(p.text)[len(p.segments):]
                async for seg in providers.browser_fallback().synthesize(" ".join(rest), p.language):
                    await emit(seg)
            if not first_sent:
                await self._send_latency(p, lat, stt_ms, stt_provider, t_ready, t_reply, tts.name)
            p.streamed_all = True
            await self.send({"type": "tts_end", "turn_id": p.turn_id, "segments": len(p.segments)})
        except asyncio.CancelledError:
            raise

    async def _send_latency(self, p: PendingReply, lat: dict, stt_ms: float, stt_provider: str,
                            t_ready: float, t_reply: float, tts_provider: str) -> None:
        now = time.perf_counter()
        latency = {
            "stt_ms": round(stt_ms, 3),
            "gate1_ms": lat.get("gate1_ms"),
            "gate2_ms": lat.get("gate2_ms") if lat.get("gate2_ms") is not None else 0.0,
            "llm_tool_ms": lat.get("llm_tool_ms"),
            "tts_first_byte_ms": round((now - t_reply) * 1000, 3),
            "total_e2e_ms": round(stt_ms + (now - t_ready) * 1000, 3),
            "safety_ms": lat.get("safety_ms"),
            "tools_ms": lat.get("tools_ms"),
            "pipeline_ms": lat.get("total_ms"),
            "stt_provider": stt_provider,
            "tts_provider": tts_provider,
        }
        await self.send({"type": "latency", "turn_id": p.turn_id, **latency})
        supervisor.publish_latency(p.session_id, latency, turn_id=p.turn_id)

    # ------------------------------------------------------------------ commit / barge-in
    async def _stop_tts(self) -> None:
        task, self.tts_task = self.tts_task, None
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _commit(self, p: PendingReply, text: str, status: str, *, method: str | None = None,
                      audio_played_ms: float | None = None) -> None:
        if p.committed:
            return
        p.committed = True
        if text:
            await sm.append_turn(p.session_id, "AGENT", text, "VOICE")
        dropped = len(p.text) - len(text)
        if status == "INTERRUPTED":
            await pii_masker.write_audit_log(p.session_id, "BARGE_IN", "caller", {
                "turn_id": p.turn_id, "audio_played_ms": audio_played_ms, "spoken_chars": len(text),
                "dropped_chars": dropped, "method": method,
            })
        supervisor.publish_agent_turn(p.session_id, turn_id=p.turn_id, text=text, channel="VOICE", status=status,
                                      language=p.language, engine=p.engine, guard=p.guard,
                                      citations=p.citations, dropped_chars=dropped)

    def _elapsed_ms(self, p: PendingReply) -> float:
        return (time.perf_counter() - p.tts_started_at) * 1000 if p.tts_started_at else 0.0

    async def _settle_pending(self, reason: str) -> None:
        """Commit a reply the caller never explicitly acknowledged (next turn / hang-up)."""
        p = self.pending
        if not p or p.committed:
            return
        still_streaming = self.tts_task is not None and not self.tts_task.done()
        await self._stop_tts()
        if p.streamed_all and not still_streaming:
            await self._commit(p, p.text, "COMMITTED")
        else:  # cut off mid-stream: keep only what plausibly played
            spoken, method = reconcile_spoken(p.text, p.segments, self._elapsed_ms(p), None)
            await self._commit(p, spoken, "INTERRUPTED", method=f"{reason}:{method}",
                               audio_played_ms=round(self._elapsed_ms(p), 1))

    async def _barge_in(self, f: dict) -> None:
        p = self.pending
        if not p or p.committed:
            await self.send({"type": "barge_in_ack", "turn_id": f.get("turn_id"), "committed_text": None,
                             "dropped_chars": 0, "method": "nothing_pending"})
            return
        if f.get("turn_id") not in (None, p.turn_id):
            await self.error("STALE_TURN", f"barge_in for {f.get('turn_id')!r}; current turn is {p.turn_id!r}.")
            return
        await self._stop_tts()
        await self.send({"type": "tts_stop", "turn_id": p.turn_id, "reason": "barge_in"})
        played = _num(f.get("audio_played_ms"), 0.0, 0.0, 600_000.0)
        spoken_hint = f.get("text_spoken") if isinstance(f.get("text_spoken"), str) else None
        spoken, method = reconcile_spoken(p.text, p.segments, played, spoken_hint)
        await self._commit(p, spoken, "INTERRUPTED", method=method, audio_played_ms=played)
        await self.send({"type": "barge_in_ack", "turn_id": p.turn_id, "committed_text": spoken,
                         "dropped_chars": len(p.text) - len(spoken), "method": method})

    async def _playback_done(self, f: dict) -> None:
        p = self.pending
        if not p or p.committed or f.get("turn_id") not in (None, p.turn_id):
            return
        if self.tts_task is not None and not self.tts_task.done():
            await self.tts_task  # browser said it finished; let the stream close cleanly
        await self._commit(p, p.text, "COMMITTED")

    async def _hang_up(self) -> None:
        with contextlib.suppress(Exception):
            await self._settle_pending(reason="hang_up")


def _num(v, default: float, lo: float, hi: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x:  # NaN
        return default
    return min(max(x, lo), hi)


@router.websocket("/ws/voice/{session_id}")
async def voice_ws(ws: WebSocket, session_id: str):
    if not _SESSION_ID_RE.match(session_id):
        await ws.close(code=1008)
        return
    await ws.accept()
    call = VoiceCall(ws, session_id)
    ACTIVE_CALLS.add(call)
    try:
        await call.run()
    finally:
        ACTIVE_CALLS.discard(call)
