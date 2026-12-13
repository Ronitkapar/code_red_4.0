"""The 9 tools the receptionist may call, with patient scoping, retry and audit.

The LLM (or the offline engine) never calls hms.service directly: every call goes through
ToolRunner, which
  * rejects anything outside the 9-tool whitelist,
  * injects identity from the session (caller ID phone, verified patient, session id) so the
    model never sees or chooses a raw phone number or another patient's records,
  * retries a timed-out / 503 HMS call once after 300 ms, then reports FAILED (TOOL_FAILURE),
  * writes a masked TOOL_CALL audit row per call.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import config
from agent import state_machine as sm
from hms import service
from hms.common import HMSError
from rag.retriever import retrieve_hospital_policy
from safety import pii_masker

S, I, O = "STRING", "INTEGER", "OBJECT"


def _decl(name: str, description: str, props: dict[str, tuple[str, str]], required: list[str] | None = None) -> dict:
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": O,
            "properties": {k: {"type": t, "description": d} for k, (t, d) in props.items()},
            **({"required": required} if required else {}),
        },
    }


# Gemini functionDeclarations. Identity fields (phone, patient_id, session_id) are injected by ToolRunner.
TOOL_DECLARATIONS: list[dict] = [
    _decl("patient_lookup", "Look up the caller in the hospital system using their caller-ID phone "
          "(injected automatically) or an ABHA number.", {"abha": (S, "Optional 14-digit ABHA number")}),
    _decl("register_patient", "Register a new patient (caller-ID phone is injected). Call only after the caller "
          "gave name and age.", {"name": (S, "Full name"), "age": (I, "Age in years"),
                                 "payer_type": (S, "e.g. 'Star Health TPA', 'Self-Pay'"),
                                 "abha_id": (S, "Optional ABHA number")}, ["name"]),
    _decl("check_availability", "List open OPD slots (and doctor delays / alternate doctors).",
          {"dept": (S, "Cardiology | General Medicine | Orthopedics | Diagnostics / Pathology"),
           "doctor_id": (S, "doc_sharma | doc_rao | doc_nair | doc_patel | doc_iyer"),
           "date": (S, "YYYY-MM-DD; omit for tomorrow"), "after": (S, "Only slots at/after HH:MM")}),
    _decl("book_appointment", "Atomically book a slot for the verified caller and push the OPD token to WhatsApp.",
          {"slot_id": (S, "slot id from check_availability"), "doctor_id": (S, "doctor id (with slot_time)"),
           "slot_time": (S, "HH:MM (with doctor_id)"), "reason": (S, "Short visit reason, no diagnosis")}),
    _decl("reschedule_appointment", "Move the caller's active appointment to a new slot (auto waitlist backfill).",
          {"new_slot_time": (S, "HH:MM"), "new_slot_id": (S, "slot id"),
           "new_doctor_id": (S, "Only to switch doctor in the same department"),
           "appointment_id": (S, "Omit to use the caller's active appointment")}),
    _decl("cancel_appointment", "Cancel the caller's active appointment, free the slot, and notify waitlist.",
          {"appointment_id": (S, "Omit to use the caller's active appointment"),
           "reason": (S, "Optional short cancellation reason")}),
    _decl("get_queue_status", "Queue position, doctor delay and expected start for the caller's appointment.",
          {"appointment_id": (S, "Omit to use the caller's active appointment")}),
    _decl("get_billing_and_report_status", "Billing balance, TPA status and lab-report readiness for the verified "
          "caller (status only, never values).", {}),
    _decl("escalate_to_staff", "Hand the call to human staff (warm handoff).",
          {"urgency": (S, "HIGH | CRITICAL"), "reason": (S, "Short reason code"),
           "summary": (S, "One-line operational summary, no diagnosis")}, ["urgency", "reason"]),
    _decl("retrieve_hospital_policy", "Search the approved hospital knowledge base (prep, documents, timings, "
          "directions, policies). Answer ONLY from returned chunks and cite doc_id; NO_APPROVED_SOURCE means refuse.",
          {"query": (S, "The caller's question")}, ["query"]),
]
TOOL_NAMES = tuple(d["name"] for d in TOOL_DECLARATIONS)

_CALLABLES = {
    "patient_lookup": service.patient_lookup,
    "register_patient": service.register_patient,
    "check_availability": service.check_availability,
    "book_appointment": service.book_appointment,
    "reschedule_appointment": service.reschedule_appointment,
    "cancel_appointment": service.cancel_appointment,
    "get_queue_status": service.get_queue_status,
    "get_billing_and_report_status": service.get_billing_and_report_status,
    "escalate_to_staff": service.escalate_to_staff,
    "retrieve_hospital_policy": retrieve_hospital_policy,
}
_ALLOWED_ARGS = {d["name"]: set(d["parameters"]["properties"]) for d in TOOL_DECLARATIONS}
_NEEDS_PATIENT = {"book_appointment", "reschedule_appointment", "cancel_appointment", "get_queue_status", "get_billing_and_report_status"}
_MUTATING = {"book_appointment", "reschedule_appointment", "cancel_appointment", "escalate_to_staff"}
_DB_WRITING = _MUTATING | {"register_patient"}
_RETRYABLE = {503, 504}


class ScopeError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class ToolRunner:
    def __init__(self, session: sm.JourneySession, channel: str = "VOICE", *,
                 gate2_cleared: asyncio.Event | None = None):
        self.session = session
        self.channel = channel
        self.gate2_cleared = gate2_cleared
        self.records: list[dict] = []
        self.whatsapp_ids: list[tuple[str, str]] = []  # (message_id, kind)
        self.citations: list[dict] = []
        self._deferred_audits: list[tuple[str, str, str, dict, float]] = []

    # ----------------------------------------------------------------- queries on the records
    @property
    def failed(self) -> bool:
        return any(r["status"] == "FAILED" for r in self.records)

    @property
    def tools_ms(self) -> float:
        return round(sum(r["latency_ms"] for r in self.records), 3)

    # ----------------------------------------------------------------- scoping
    async def _scoped_args(self, name: str, args: dict) -> dict:
        s = self.session
        unknown = set(args) - _ALLOWED_ARGS[name] - {"patient_id"}
        if unknown:
            raise ScopeError("INVALID_ARGUMENTS", f"Unexpected arguments: {', '.join(sorted(unknown))}.")
        kw = {k: v for k, v in args.items() if v not in (None, "") and k != "patient_id"}

        if name in _NEEDS_PATIENT or args.get("patient_id"):
            if not s.patient_id:
                raise ScopeError("PATIENT_NOT_VERIFIED", "Caller identity is not verified yet.")
            if args.get("patient_id") and args["patient_id"] != s.patient_id:
                raise ScopeError("PATIENT_SCOPE_VIOLATION", "Requested another patient's data.")

        if name == "patient_lookup":
            if s.caller_phone:
                kw["phone"] = s.caller_phone
            if not kw:
                raise ScopeError("NO_CALLER_ID", "No caller phone or ABHA available for lookup.")
        elif name == "register_patient":
            if not s.caller_phone:
                raise ScopeError("NO_CALLER_ID", "Registration needs the caller's phone number.")
            kw["phone"] = s.caller_phone
        elif name == "book_appointment":
            kw["patient_id"] = s.patient_id
            kw["session_id"] = s.session_id
            kw["channel"] = self.channel
            slot_key = kw.get("slot_id") or f"{kw.get('doctor_id')}@{kw.get('slot_time')}"
            kw["idempotency_key"] = f"{s.session_id}:{slot_key}"
        elif name in ("reschedule_appointment", "get_queue_status", "cancel_appointment"):
            appt_id = kw.get("appointment_id") or s.active_appointment_id
            if not appt_id:
                raise ScopeError("NO_ACTIVE_APPOINTMENT", "The caller has no active appointment.")
            appt = await sm.appointment_brief(appt_id)
            if appt and appt["patient_id"] != s.patient_id:
                raise ScopeError("PATIENT_SCOPE_VIOLATION", "Appointment belongs to another patient.")
            kw["appointment_id"] = appt_id
            if name == "cancel_appointment":
                kw["patient_id"] = s.patient_id
                kw["session_id"] = s.session_id
        elif name == "get_billing_and_report_status":
            if not s.phi_verified:
                raise ScopeError("PHI_NOT_VERIFIED", "Patient identity must be verified before accessing billing or lab reports.")
            kw["patient_id"] = s.patient_id
        elif name == "escalate_to_staff":
            kw.setdefault("reason", "CALLER_REQUEST")
            kw.setdefault("summary", "Caller needs staff assistance.")
            kw["session_id"] = s.session_id
            kw["patient_id"] = s.patient_id
            kw["entities"] = {k: v for k, v in s.entities.items() if not k.startswith("_")}
        elif name == "retrieve_hospital_policy":
            kw = {"query": str(kw.get("query", ""))[:500]}
        return kw

    # ----------------------------------------------------------------- execution
    async def call(self, name: str, args: dict | None = None) -> dict:
        args = dict(args or {})
        t0 = time.perf_counter()
        rec: dict[str, Any] = {"tool": name, "args": pii_masker.mask_payload(args), "status": "OK",
                               "attempts": 0, "latency_ms": 0.0, "result": None, "error": None}
        if name not in _CALLABLES:
            rec.update(status="REJECTED", error={"code": "TOOL_NOT_ALLOWED",
                                                 "message": f"'{name}' is not one of the permitted tools."})
            return await self._finish(rec, t0)
        try:
            kw = await self._scoped_args(name, args)
        except ScopeError as e:
            rec.update(status="REJECTED", error={"code": e.code, "message": e.message})
            return await self._finish(rec, t0)

        fn = _CALLABLES[name]
        if self.gate2_cleared is not None and name in _DB_WRITING:
            await self.gate2_cleared.wait()
        for attempt in (1, 2):
            rec["attempts"] = attempt
            try:
                if name == "retrieve_hospital_policy":
                    result = await fn(kw["query"])
                else:
                    result = await asyncio.wait_for(fn(**kw), timeout=config.TOOL_TIMEOUT_S)
                rec.update(status="OK", result=result, error=None)
                break
            except (HMSError, asyncio.TimeoutError) as e:
                status_code = e.status_code if isinstance(e, HMSError) else 504
                code = e.code if isinstance(e, HMSError) else "HMS_TIMEOUT"
                msg = e.message if isinstance(e, HMSError) else "Tool call timed out."
                if status_code in _RETRYABLE:
                    rec.update(status="FAILED", error={"code": code, "message": msg})
                    if attempt == 1:
                        await asyncio.sleep(config.HMS_RETRY_DELAY_MS / 1000)
                        continue
                else:
                    rec.update(status="ERROR", error={"code": code, "message": msg,
                                                      **getattr(e, "extra", {})})
                break
        return await self._finish(rec, t0, raw=rec.get("result"))

    async def _finish(self, rec: dict, t0: float, raw: dict | None = None) -> dict:
        rec["latency_ms"] = round((time.perf_counter() - t0) * 1000, 3)
        if raw is not None:
            await self._post_success(rec["tool"], raw)
            rec["result"] = pii_masker.mask_payload(raw)
        self.records.append(rec)
        sid = self.session.session_id
        audits = [
            (sid, "TOOL_CALL", "agent",
             {"tool": rec["tool"], "args": rec["args"], "status": rec["status"], "attempts": rec["attempts"],
              "error": rec["error"]},
             rec["latency_ms"]),
        ]
        if rec["status"] == "FAILED":
            audits.append((
                sid, "TOOL_FAILURE", "agent",
                {"tool": rec["tool"], "attempts": rec["attempts"], "error": rec["error"],
                 "fallback": "HONEST_REFUSAL_OFFER_HANDOFF"},
                rec["latency_ms"],
            ))
        if self.gate2_cleared is not None and not self.gate2_cleared.is_set():
            self._deferred_audits.extend(audits)
        else:
            for a_sid, a_type, a_actor, a_payload, a_lat in audits:
                await pii_masker.write_audit_log(a_sid, a_type, a_actor, a_payload, a_lat)
        return rec

    async def flush_audits(self) -> None:
        for a_sid, a_type, a_actor, a_payload, a_lat in self._deferred_audits:
            await pii_masker.write_audit_log(a_sid, a_type, a_actor, a_payload, a_lat)
        self._deferred_audits.clear()

    async def _post_success(self, name: str, result: dict) -> None:
        """Keep the journey row in sync with what the tool did."""
        s = self.session
        if name == "patient_lookup":
            if result["status"] == "FOUND":
                await sm.attach_patient(s, result["patients"][0], "patient_lookup")
            elif result["status"] == "NOT_FOUND":
                s.entities["lookup"] = "NOT_FOUND"
                await sm.save(s)
                if s.journey_state in ("NEW", "VERIFYING"):
                    await sm.transition(s, "INTAKE", "patient_lookup:NOT_FOUND")
        elif name == "register_patient":
            s.phi_verified = True
            await sm.attach_patient(s, result["patient"], "register_patient")
        elif name in _MUTATING:
            appt = result.get("appointment")
            if name == "cancel_appointment":
                await sm.refresh(s, name)
                s.active_appointment_id = None
            else:
                if appt:
                    s.active_appointment_id = appt["id"]
                await sm.refresh(s, name)
            if result.get("whatsapp_message_id"):
                kind = (
                    "BOOKING_CONFIRMATION" if name == "book_appointment"
                    else "CANCELLATION_CONFIRMATION" if name == "cancel_appointment"
                    else "RESCHEDULE_UPDATE"
                )
                self.whatsapp_ids.append((result["whatsapp_message_id"], kind))
            bf = result.get("waitlist_backfill")
            if bf and bf.get("whatsapp_message_id"):
                self.whatsapp_ids.append((bf["whatsapp_message_id"], "WAITLIST_OFFER"))
        elif name == "retrieve_hospital_policy" and result.get("status") == "OK":
            for c in result["chunks"]:
                if c["confidence_score"] < result["threshold"]:
                    continue  # only cite chunks that individually clear the approval threshold
                if all(x["doc_id"] != c["doc_id"] for x in self.citations):
                    self.citations.append({"doc_id": c["doc_id"], "title": c["title"],
                                           "confidence_score": c["confidence_score"]})

    def compact(self, rec: dict) -> dict:
        """What the LLM sees from a tool call (masked)."""
        if rec["status"] == "OK":
            return {"status": "OK", "result": rec["result"]}
        return {"status": rec["status"], "error": rec["error"]}
