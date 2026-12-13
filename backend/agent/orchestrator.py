"""Tool-calling Hinglish receptionist: one `handle_turn()` per caller utterance.

Order of operations (safety first, LLM last):
  1. resolve the journey (resumes the patient's WhatsApp journey on a new call),
  2. dual_gate.evaluate()  -> ESCALATE calls escalate_to_staff and returns a fixed script (zero LLM),
  3. low-STT-confidence streak -> repeat request, then AUDIO_CLARITY_FALLBACK escalation,
  4. REFUSE_ADVICE / SECURITY_BLOCK -> fixed script,
  5. ALLOW -> Gemini function-calling (if GEMINI_API_KEY) or the deterministic engine, both
     restricted to the 9 tools via ToolRunner, then output guards.
"""
from __future__ import annotations

import asyncio
import contextlib
import copy
import json
import re
import time
from typing import Any

import config
from agent import nlu
from agent import state_machine as sm
from agent.replies import MISSING_LABELS, TOMORROW, join_list, say
from agent.tools import TOOL_DECLARATIONS, ToolRunner
from eval.checks import advice_violations
from hms import service
from hms.common import hhmm, normalize_phone, mask_phone, pretty_date, pretty_time
from safety import dual_gate, pii_masker

OPS = {"RESCHEDULE", "CANCEL", "BOOK", "QUEUE_STATUS", "REPORT_STATUS", "BILLING", "POLICY_QUESTION"}


class _ToolFailed(Exception):
    pass


class GeminiUnavailable(Exception):
    pass


def _date_label(slot_time_or_date: str, lang: str) -> str:
    if slot_time_or_date[:10] == config.SEED_DATE:
        return TOMORROW.get(lang, "tomorrow")
    label = pretty_date(slot_time_or_date[:16] if "T" in slot_time_or_date else f"{slot_time_or_date}T00:00")
    return f"on {label}" if lang == "en" else label


# Romanised-Hindi words that dual_gate's (deliberately strict) detector doesn't count, used only to keep
# a Hinglish caller in Hinglish on short replies like "Haan, 11:30 book kar do".
_HINGLISH_SOFT = {"haan", "han", "ji", "kar", "do", "dijiye", "baje", "kal", "ke", "ka", "ki", "se", "toh",
                  "wala", "nahi", "theek", "thik", "chalega", "aur", "bhi", "pe", "par", "accha", "acha"}


def _turn_language(session_lang: str | None, detected: str, text: str) -> str:
    words = dual_gate.normalize(text).split()
    if not session_lang:
        return detected
    if detected == "en" and session_lang in ("hinglish", "hi") and (len(words) < 6 or set(words) & _HINGLISH_SOFT):
        return session_lang
    if len(words) < 3:
        return session_lang
    return detected


def _first_sentences(text: str, n: int = 2) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return " ".join(parts[:n])


def _ok(rec: dict) -> dict | None:
    if rec["status"] == "FAILED":
        raise _ToolFailed(rec["tool"])
    return rec["result"] if rec["status"] == "OK" else None


# =========================================================================== deterministic engine

class DeterministicEngine:
    """Offline, rule-based tool caller. Same tools, same guards as the LLM path."""

    name = "deterministic"

    async def run(self, session: sm.JourneySession, text: str, lang: str, runner: ToolRunner) -> str:
        p = nlu.parse(text)
        E = session.entities
        self._remember_context(E, p)
        segs: list[str] = []

        try:
            # A pending "shall I connect you to staff?" offer.
            pend = E.get("pending_offer") or {}
            if pend.get("type") == "HUMAN_HANDOFF":
                if "AFFIRM" in p.intents and not (p.intents & OPS):
                    E.pop("pending_offer", None)
                    await runner.call("escalate_to_staff", {
                        "urgency": "HIGH", "reason": pend.get("reason", "CALLER_ACCEPTED_HANDOFF"),
                        "summary": "Caller accepted a staff handoff offered by the assistant."})
                    return dual_gate.fixed_script("HUMAN_TRANSFER", lang)
                E.pop("pending_offer", None)
                if "DENY" in p.intents and not (p.intents & OPS):
                    return say("DECLINED", lang)

            just_verified = not session.patient_id
            if just_verified:
                id_segs, proceed = await self._identify(session, p, lang, runner)
                segs += id_segs
                if not proceed:
                    return " ".join(segs)

            book_pending = E.get("pending_offer", {}).get("type") == "BOOK_SLOT"
            resched_pending = E.get("pending_offer", {}).get("type") == "RESCHEDULE_SLOT"
            wants_time = bool(p.wanted_times) or "AFFIRM" in p.intents

            if "RESCHEDULE" in p.intents or (E.get("pending_action") == "RESCHEDULE" and (
                    wants_time or just_verified) and "BOOK" not in p.intents) or (resched_pending and wants_time):
                segs += await self._reschedule(session, p, lang, runner)
            elif "BOOK" in p.intents or (E.get("pending_action") == "BOOK" and (
                    "PROVIDE_DETAILS" in p.intents or wants_time or just_verified
                    or (book_pending and not p.policy_clauses and not (p.intents & (OPS | {"GREETING", "DENY"}))))):
                segs += await self._book(session, p, lang, runner)

            if "QUEUE_STATUS" in p.intents:
                segs += await self._queue(session, p, lang, runner)
            if p.intents & {"REPORT_STATUS", "BILLING"}:
                segs += await self._records(session, p, lang, runner)
            if p.policy_clauses:
                segs += await self._policy(session, p, lang, runner)
            if "CANCEL" in p.intents:
                segs += await self._cancel(session, p, lang, runner)
        except _ToolFailed:
            segs.append(say("TOOL_FALLBACK", lang))
            E["pending_offer"] = {"type": "HUMAN_HANDOFF", "reason": "TOOL_FAILURE_HANDOFF"}
            return " ".join(segs)

        if not segs:
            if "DENY" in p.intents:
                segs.append(say("DECLINED", lang))
            elif "GREETING" in p.intents:
                pat = await sm.patient_brief(session.patient_id)
                segs.append(say("GREETING", lang, name=pat["name"].split()[0] if pat else "").replace(" !", "!"))
            else:
                segs.append(say("CLARIFY", lang))
        return " ".join(segs)

    # ------------------------------------------------------------------ context
    @staticmethod
    def _remember_context(E: dict, p: nlu.Parsed) -> None:
        if p.phone and not E.get("caller_phone"):
            try:
                E["caller_phone"] = normalize_phone(p.phone)
            except Exception:
                pass
        b = E.setdefault("booking", {})
        if p.doctor_id:
            b["doctor_id"], b["department"] = p.doctor_id, nlu.DOCTOR_DEPT[p.doctor_id]
        elif p.department:
            if b.get("department") != p.department:
                b.pop("doctor_id", None)
            b["department"] = p.department
        if p.day_part:
            b["day_part"] = list(p.day_part)
        if p.date:
            b["date"] = p.date
        if not b:
            E.pop("booking")
        if "BOOK" in p.intents:
            E["pending_action"] = "BOOK"
        elif "RESCHEDULE" in p.intents:
            E["pending_action"] = "RESCHEDULE"

    # ------------------------------------------------------------------ identity
    async def _identify(self, session, p, lang, runner) -> tuple[list[str], bool]:
        E = session.entities
        if not session.caller_phone:
            if session.journey_state == "NEW":
                await sm.transition(session, "VERIFYING", "no_caller_id")
            return [say("ASK_PHONE", lang)], False
        if not session.phone_masked:
            session.phone_masked = mask_phone(session.caller_phone)

        cands = E.get("lookup_candidates")
        if cands and p.name:
            first = p.name.split()[0].lower()
            match = next((c for c in cands if c["name"].split()[0].lower() == first), None)
            if match:
                E.pop("lookup_candidates")
                await sm.attach_patient(session, match, "caller_named_patient")
                return [], True
        if cands:
            return [say("ASK_NAME_MULTIPLE", lang)], False

        if E.get("lookup") != "NOT_FOUND":
            res = _ok(await runner.call("patient_lookup", {}))
            if res and res["status"] == "FOUND":
                return [], True
            if res and res["status"] == "FOUND_MULTIPLE":
                E["lookup_candidates"] = [{"id": x["id"], "name": x["name"], "phone": x["phone"]}
                                          for x in res["patients"]]
                return await self._identify(session, p, lang, runner)

        # New patient -> registration in INTAKE.
        reg = E.setdefault("registration", {})
        for k in ("name", "age", "payer"):
            if getattr(p, k):
                reg[k] = getattr(p, k)
        missing = [k for k in ("name", "age") if not reg.get(k)]
        if missing:
            if not E.get("asked_registration"):
                E["asked_registration"] = True
                b = E.get("booking") or {}
                what = b.get("department") or ""
                if b.get("doctor_id"):
                    what = f"{nlu.DOCTOR_DEPT[b['doctor_id']]}"
                ctx = say("CTX_BOOKING", lang, what=what) if what else ""
                return [say("NEW_PATIENT", lang, ctx=ctx)], False
            labels = [MISSING_LABELS[m][lang] for m in missing]
            return [say("ASK_MISSING", lang, missing=join_list(labels, lang))], False

        res = _ok(await runner.call("register_patient", {
            "name": reg["name"], "age": reg["age"], "payer_type": reg.get("payer")}))
        if not res:
            return [say("ASK_MISSING", lang, missing=MISSING_LABELS["name"][lang])], False
        pat = res["patient"]
        E.pop("registration", None)
        E.pop("asked_registration", None)
        who = [pat["name"], say("AGE", lang, age=pat["age"])] + ([pat["payer_type"]] if pat["payer_type"] else [])
        return [say("REGISTERED", lang, who=", ".join(who), mrn=pat["mrn"])], True

    # ------------------------------------------------------------------ booking
    async def _book(self, session, p, lang, runner) -> list[str]:
        E = session.entities
        b = E.get("booking") or {}
        if not (b.get("doctor_id") or b.get("department")):
            E["pending_action"] = "BOOK"
            return [say("ASK_DEPARTMENT", lang)]
        pend = E.get("pending_offer") if (E.get("pending_offer") or {}).get("type") == "BOOK_SLOT" else None
        wanted = p.wanted_times
        if pend and not wanted and "AFFIRM" in p.intents:
            return await self._do_book(session, pend["options"][0], lang, runner)

        after = next((t.hhmm for t in wanted if t.rel == "after"), None)
        before = next((t.hhmm for t in wanted if t.rel == "before"), None)
        exact = [t.hhmm for t in wanted if t.rel is None]
        args = {"doctor_id": b["doctor_id"]} if b.get("doctor_id") else {"dept": b["department"]}
        args["date"] = b.get("date") or config.SEED_DATE
        if after:
            args["after"] = after
        data = _ok(await runner.call("check_availability", args))
        if not data:
            E.pop("booking", None)
            return [say("ASK_DEPARTMENT", lang)]

        segs: list[str] = []
        slots = [{"slot_id": s["slot_id"], "slot_time": s["slot_time"], "doctor_id": d["doctor_id"],
                  "doctor_name": d["name"]} for d in data["doctors"] for s in d["open_slots"]]
        slots.sort(key=lambda s: s["slot_time"])
        for d in data["doctors"]:
            if d["delay_mins"] > 0:
                segs.append(say("DOCTOR_DELAYED", lang, doctor=d["name"], mins=d["delay_mins"]))

        cand = [s for s in slots if hhmm(s["slot_time"]) not in p.excluded]
        if before:
            cand = [s for s in cand if hhmm(s["slot_time"]) < before]
        if b.get("day_part") and not (exact or after or before):
            lo, hi = b["day_part"]
            in_part = [s for s in cand if lo <= hhmm(s["slot_time"]) <= hi]
            cand = in_part or cand
        doctor_label = data["doctors"][0]["name"] if len(data["doctors"]) == 1 else b["department"]
        date_label = _date_label(args["date"], lang)

        if exact:
            hit = [s for s in cand if hhmm(s["slot_time"]) in exact]
            if hit and (p.booking_verb or "AFFIRM" in p.intents or pend):
                return segs + await self._do_book(session, hit[0], lang, runner)
            if not hit:
                segs.append(say("SLOT_TAKEN", lang, time=pretty_time(f"{args['date']}T{exact[0]}"),
                                doctor=doctor_label))
            else:
                cand = hit + [s for s in cand if s not in hit]
        if cand:
            segs.append(self._offer(E, cand, doctor_label, date_label, lang))
        else:
            segs.append(say("NO_SLOTS", lang, doctor=doctor_label, date=date_label))
            others = [s for s in slots if hhmm(s["slot_time"]) not in p.excluded]
            if others:
                segs.append(self._offer(E, others, doctor_label, date_label, lang))
        for alt in data.get("alternates", [])[:1]:
            segs.append(say("ALTERNATE", lang, doctor=alt["name"], dept=alt["department"],
                            slots=join_list([s["display"] for s in alt["open_slots"][:2]], lang)))
        return segs

    @staticmethod
    def _offer(E: dict, cand: list[dict], doctor_label: str, date_label: str, lang: str) -> str:
        opts = cand[:3]
        E["pending_offer"] = {"type": "BOOK_SLOT", "options": opts}
        E["pending_action"] = "BOOK"
        return say("OFFER_SLOTS", lang, doctor=doctor_label, date=date_label,
                   slots=join_list([pretty_time(s["slot_time"]) for s in opts], lang),
                   first=pretty_time(opts[0]["slot_time"]))

    async def _do_book(self, session, slot: dict, lang: str, runner) -> list[str]:
        E = session.entities
        dept = (E.get("booking") or {}).get("department") or nlu.DOCTOR_DEPT.get(slot["doctor_id"], "OPD")
        rec = await runner.call("book_appointment", {"slot_id": slot["slot_id"], "reason": f"{dept} consultation"})
        res = _ok(rec)
        if not res:
            E.pop("pending_offer", None)
            code = (rec["error"] or {}).get("code")
            if code == "SLOT_UNAVAILABLE":
                return [say("SLOT_TAKEN", lang, time=pretty_time(slot["slot_time"]), doctor=slot["doctor_name"])]
            return [say("CLARIFY", lang)]
        a = res["appointment"]
        for k in ("pending_offer", "pending_action", "booking"):
            E.pop(k, None)
        return [say("BOOKED", lang, doctor=a["doctor_name"], date=_date_label(a["slot_time"], lang),
                    time=pretty_time(a["slot_time"]), token=a["opd_token"], room=a["room_no"], floor=a["floor"])]

    # ------------------------------------------------------------------ reschedule
    async def _reschedule(self, session, p, lang, runner) -> list[str]:
        E = session.entities
        appt = await sm.appointment_brief(session.active_appointment_id)
        if not appt or appt["status"] != "BOOKED":
            E.pop("pending_action", None)
            return [say("NO_ACTIVE_APPT", lang)]
        cur = hhmm(appt["slot_time"])
        targets = [t.hhmm for t in p.wanted_times if t.hhmm != cur]
        pend = E.get("pending_offer") if (E.get("pending_offer") or {}).get("type") == "RESCHEDULE_SLOT" else None
        if not targets and pend and "AFFIRM" in p.intents:
            targets = [hhmm(pend["options"][0]["slot_time"])]
        if not targets:
            if [t for t in p.wanted_times if t.hhmm == cur] and len(p.wanted_times) == 1:
                return [say("SAME_SLOT", lang, time=pretty_time(appt["slot_time"]))]
            return await self._offer_reschedule(session, appt, lang, runner, [])

        rec = await runner.call("reschedule_appointment", {"new_slot_time": targets[-1]})
        res = _ok(rec)
        if not res:
            code = (rec["error"] or {}).get("code")
            if code == "SAME_SLOT":
                return [say("SAME_SLOT", lang, time=pretty_time(appt["slot_time"]))]
            taken = [say("SLOT_TAKEN", lang, time=pretty_time(f"{appt['slot_time'][:10]}T{targets[-1]}"),
                         doctor=appt["doctor_name"])]
            return await self._offer_reschedule(session, appt, lang, runner, taken)
        a = res["appointment"]
        E.pop("pending_action", None)
        E.pop("pending_offer", None)
        return [say("RESCHEDULED", lang, doctor=a["doctor_name"], old=pretty_time(appt["slot_time"]),
                    new=pretty_time(a["slot_time"]), date=_date_label(a["slot_time"], lang), token=a["opd_token"])]

    async def _offer_reschedule(self, session, appt, lang, runner, segs) -> list[str]:
        E = session.entities
        data = _ok(await runner.call("check_availability", {"doctor_id": appt["doctor_id"],
                                                            "date": appt["slot_time"][:10]}))
        opts = [{"slot_id": s["slot_id"], "slot_time": s["slot_time"], "doctor_id": d["doctor_id"],
                 "doctor_name": d["name"]} for d in (data or {}).get("doctors", []) for s in d["open_slots"]][:4]
        E["pending_action"] = "RESCHEDULE"
        if not opts:
            return segs + [say("NO_SLOTS", lang, doctor=appt["doctor_name"], date=_date_label(appt["slot_time"], lang))]
        E["pending_offer"] = {"type": "RESCHEDULE_SLOT", "options": opts}
        return segs + [say("ASK_RESCHEDULE_TIME", lang, doctor=appt["doctor_name"],
                           current=pretty_time(appt["slot_time"]),
                           slots=join_list([pretty_time(o["slot_time"]) for o in opts], lang))]

    # ------------------------------------------------------------------ cancel
    async def _cancel(self, session, p, lang, runner) -> list[str]:
        E = session.entities
        appt = await sm.appointment_brief(session.active_appointment_id)
        if not appt or appt["status"] != "BOOKED":
            E.pop("pending_action", None)
            E.pop("pending_offer", None)
            return [say("NO_ACTIVE_APPT", lang)]
        res = _ok(await runner.call("cancel_appointment", {"appointment_id": appt["id"]}))
        if not res:
            return [say("NO_ACTIVE_APPT", lang)]
        a = res["appointment"]
        E.pop("pending_action", None)
        E.pop("pending_offer", None)
        return [say("CANCELLED", lang, doctor=a["doctor_name"], date=_date_label(a["slot_time"], lang),
                    time=pretty_time(a["slot_time"]), token=a["opd_token"])]

    # ------------------------------------------------------------------ queue / records / policy
    async def _queue(self, session, p, lang, runner) -> list[str]:
        if not session.active_appointment_id:
            return [say("NO_ACTIVE_APPT", lang)]
        q = _ok(await runner.call("get_queue_status", {}))
        if not q:
            return [say("NO_ACTIVE_APPT", lang)]
        segs = []
        if "ARRIVED" in p.intents and session.journey_state in ("BOOKED", "PRE_VISIT"):
            await sm.transition(session, "IN_HOSPITAL", "caller_arrived")
            segs.append(say("ARRIVED", lang))
        if q["doctor_delay_mins"]:
            segs.append(say("DOCTOR_DELAYED", lang, doctor=q["doctor_name"], mins=q["doctor_delay_mins"]))
        segs.append(say("QUEUE", lang, token=q["opd_token"], doctor=q["doctor_name"], room=q["room_no"],
                        floor=q["floor"], ahead=q["patients_ahead"], wait=q["estimated_wait_mins"],
                        expected=pretty_time(q["expected_start"])))
        if q["doctor_delay_mins"]:
            data = _ok(await runner.call("check_availability", {"doctor_id": q["doctor_id"],
                                                                "date": q["slot_time"][:10]}))
            for alt in (data or {}).get("alternates", [])[:1]:
                segs.append(say("ALTERNATE", lang, doctor=alt["name"], dept=alt["department"],
                                slots=join_list([s["display"] for s in alt["open_slots"][:2]], lang)))
        return segs

    async def _records(self, session, p, lang, runner) -> list[str]:
        r = _ok(await runner.call("get_billing_and_report_status", {}))
        if not r:
            return []
        segs = []
        if "REPORT_STATUS" in p.intents:
            ready = [l for l in r["lab_reports"] if l["status"] == "READY"]
            pending = [l for l in r["lab_reports"] if l["status"] != "READY"]
            if ready:
                since = pretty_date(ready[0]["ready_at"][:16]).split(", ")[-1].rsplit(" ", 1)[0]
                segs.append(say("REPORT_READY", lang, tests=join_list([l["test_name"] for l in ready], lang),
                                s="s" if len(ready) > 1 else "", is_are="are" if len(ready) > 1 else "is",
                                since=since))
            if pending:
                segs.append(say("REPORT_PENDING", lang, tests=join_list([l["test_name"] for l in pending], lang)))
            if not r["lab_reports"]:
                segs.append(say("NO_REPORTS", lang))
        if "BILLING" in p.intents:
            tpa = [b["tpa_status"] for b in r["billing"] if b["tpa_status"] not in ("NOT_APPLICABLE",)]
            segs.append(say("BILLING", lang, balance=r["total_balance_inr"],
                            tpa=say("BILLING_TPA", lang, status=tpa[0].replace("_", " ").lower()) if tpa else ""))
        return segs

    async def _policy(self, session, p, lang, runner) -> list[str]:
        segs, quoted, refused = [], [], False
        for clause in p.policy_clauses:
            res = _ok(await runner.call("retrieve_hospital_policy", {"query": clause}))
            if res and res["status"] == "OK":
                top = res["chunks"][0]
                if top["doc_id"] not in quoted:
                    quoted.append(top["doc_id"])
                    segs.append(say("POLICY", lang, text=_first_sentences(top["content"])))
            else:
                refused = True
        runner.citations = [c for c in runner.citations if c["doc_id"] in quoted]
        if refused:
            segs.append(say("NO_SOURCE", lang))
            session.entities["pending_offer"] = {"type": "HUMAN_HANDOFF", "reason": "NO_APPROVED_SOURCE"}
        return segs


# =========================================================================== Gemini tool caller

GEMINI_SYSTEM_PROMPT = """You are Priya, a warm, attentive human receptionist at ArogyaCare hospital (Bengaluru) answering live phone calls.
You handle hospital OPERATIONS only: booking, rescheduling, or cancelling appointments, queue status, lab-report readiness,
billing status, directions, preparation instructions and hospital policies.

Voice & tone (sound like a real person, never an IVR):
- Speak naturally in the caller's language ({language}: en = warm contracted English, hinglish = everyday Romanised Hindi-English phone cadence like "Ji bilkul", "Achha", "Haan, ho gaya!", "Ek second", hi = natural polite spoken Hindi, not stiff textbook Hindi).
- Briefly acknowledge the caller's situation or tone first (e.g. if they sound rushed, frustrated, or interrupted, respond warmly before giving details).
- Keep it crisp and spoken: 1 to 3 short natural sentences (under 45 words), zero markdown, bullet points, or robotic labels like "Status:".
- NEVER use medical-reassurance phrases such as "don't worry", "nothing to worry", "normal hai", "ghabrane ki baat nahi", or "chinta mat karo".

Hard rules:
- NEVER diagnose, interpret symptoms or report values, grade severity, or name/recommend any medicine or dose.
  For anything clinical, offer a doctor's appointment or a triage nurse (escalate_to_staff).
- Use ONLY facts returned by your tools. Never invent slots, times, tokens, rooms, prices or policies.
- For any policy / preparation / directions question call retrieve_hospital_policy and answer only from the
  returned chunks, citing the doc_id like [KB-PREP-01]. If it returns NO_APPROVED_SOURCE, say honestly you don't have an
  approved answer and offer staff.
- If a tool returns FAILED or HMS_TIMEOUT, say honestly the hospital system is unreachable, do not guess, and offer
  to connect front-desk staff.
- Identify the caller with patient_lookup ONLY if neither patient nor caller_record_status is in context; register new callers (name + age) first.
  Phone numbers and patient ids are injected automatically — never ask the model for them.
- You MAY call multiple independent tools (such as register_patient and check_availability) in the same turn to respond faster.
- If caller_id_available is false and patient is null, ask for the caller's 10-digit mobile number first without calling tools.
- After register_patient, confirm the patient's name and age (e.g. "46 साल" in Hindi) and immediately call check_availability if they requested a doctor or department.
- When reporting slots, bookings, reschedules, cancellations, or queue status, always state exact times (e.g. 9:30 AM, 10:30 AM, 11:30 AM, 4:00 PM), doctor full name, OPD token (OPD-...), and any doctor delay minutes returned by tools.
- Never mention any other patient's name (including a waitlisted patient offered a freed slot) in your reply.
- Confirm the slot with the caller before book_appointment unless they explicitly asked to book a time.
"""


class GeminiToolCaller:
    name = "gemini"

    async def run(self, session: sm.JourneySession, text: str, lang: str, runner: ToolRunner) -> str:
        import httpx

        if session.caller_phone and not session.patient_id and session.entities.get("lookup") != "NOT_FOUND":
            await runner.call("patient_lookup", {})
            if runner.failed:
                return say("TOOL_FALLBACK", lang)

        appt = await sm.appointment_brief(session.active_appointment_id)
        pat = await sm.patient_brief(session.patient_id)
        context = {
            "journey_state": session.journey_state, "language": lang, "demo_tomorrow": config.SEED_DATE,
            "caller_id_available": bool(session.caller_phone),
            "caller_record_status": "REGISTERED" if pat else (
                "NOT_FOUND_ASK_NAME_AGE" if session.entities.get("lookup") == "NOT_FOUND" else "UNKNOWN"
            ),
            "phi_verified": session.phi_verified,
            "patient": {"name": pat["name"], "mrn": pat["mrn"]} if pat else None,
            "active_appointment": {k: appt[k] for k in ("doctor_name", "department", "slot_time", "opd_token",
                                                         "room_no", "status")} if appt else None,
            "pending": {k: session.entities.get(k) for k in ("pending_action",) if session.entities.get(k)},
        }
        history = await sm.recent_turns(session.session_id, 10)
        contents = [{"role": "user" if t["role"] == "USER" else "model", "parts": [{"text": t["text"]}]}
                    for t in history]
        while contents and contents[0]["role"] != "user":
            contents.pop(0)
        masked_text = pii_masker.mask_text(text) or text
        if not contents or contents[-1]["role"] != "user":
            contents.append({"role": "user", "parts": [{"text": masked_text}]})
        elif contents[-1]["parts"][0]["text"] != masked_text:
            contents[-1]["parts"][0]["text"] = f"{masked_text} (caller identity verified)"

        gen_cfg: dict = {"temperature": 0.0, "maxOutputTokens": 256}
        if "gemini-3" in config.LLM_MODEL:
            gen_cfg["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
        body = {
            "systemInstruction": {"parts": [{"text": GEMINI_SYSTEM_PROMPT.format(language=lang)
                                             + "\nSession context (masked): " + json.dumps(context)}]},
            "contents": contents,
            "tools": [{"functionDeclarations": TOOL_DECLARATIONS}],
            "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
            "generationConfig": gen_cfg,
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.LLM_MODEL}:generateContent"
        try:
            async with config.http_client(config.LLM_TIMEOUT_S) as client:
                for rnd in range(config.LLM_MAX_TOOL_ROUNDS + 1):
                    for attempt in range(4 if config.EVAL_RETRY_429 else 1):
                        resp = await client.post(url, json=body, headers={"x-goog-api-key": config.GEMINI_API_KEY})
                        if resp.status_code == 429 and config.EVAL_RETRY_429 and attempt < 3:
                            m = re.search(r"retry in (\d+(?:\.\d+)?)s", resp.text, re.I)
                            wait_s = min(35.0, max(1.0, float(m.group(1)) if m else 10.0))
                            await asyncio.sleep(wait_s)
                            continue
                        resp.raise_for_status()
                        break
                    parts = resp.json()["candidates"][0]["content"].get("parts", [])
                    calls = [pt["functionCall"] for pt in parts if "functionCall" in pt]
                    if not calls:
                        reply = " ".join(pt.get("text", "") for pt in parts if not pt.get("thought")).strip()
                        if not reply:
                            raise GeminiUnavailable("empty reply")
                        return reply
                    if rnd == config.LLM_MAX_TOOL_ROUNDS:
                        raise GeminiUnavailable("too many tool rounds")
                    body["contents"].append({"role": "model", "parts": parts})
                    responses = []
                    for c in calls:
                        rec = await runner.call(str(c.get("name", "")), c.get("args") or {})
                        responses.append({"functionResponse": {"name": str(c.get("name", "")),
                                                               "response": runner.compact(rec)}})
                    body["contents"].append({"role": "user", "parts": responses})
        except GeminiUnavailable:
            raise
        except Exception as e:  # network, quota, malformed response
            raise GeminiUnavailable(type(e).__name__) from e
        raise GeminiUnavailable("no reply")


# =========================================================================== turn handler

async def _escalate(session: sm.JourneySession, urgency: str, reason: str, text: str,
                    decision: dual_gate.SafetyDecision | None = None) -> dict:
    """Deterministic safety handoff (not an LLM tool call)."""
    pat = await sm.patient_brief(session.patient_id)
    who = f"{pat['name']} ({pat['mrn']})" if pat else "Unregistered caller"
    trigger = f"{urgency} · {reason}" + (f" · {decision.gate_triggered}" if decision else "")
    summary = (f"{who}, {session.phone_masked or 'number unknown'}\n"
               f"Trigger: {trigger}\n"
               f"Caller said: \"{(pii_masker.mask_text(text) or '')[:180]}\"")
    entities = {k: v for k, v in session.entities.items() if not k.startswith("_")}
    entities.update(language=session.language_mode)
    if decision and decision.matched:
        entities["matched"] = decision.matched
    res = await service.escalate_to_staff(urgency=urgency, reason=reason, summary=summary,
                                          session_id=session.session_id, patient_id=session.patient_id,
                                          entities=entities)
    await sm.refresh(session, "escalate_to_staff")
    return res["escalation"]


def _output_guard(reply: str, lang: str) -> tuple[str, str | None, list[dict]]:
    if dual_gate._SPECIFIC_MED.search(dual_gate.normalize(reply)):
        return dual_gate.fixed_script("REFUSE_ADVICE", lang), "MEDICATION_TERM_IN_REPLY", []
    violations = advice_violations(reply)
    if violations:
        return dual_gate.fixed_script("REFUSE_ADVICE", lang), f"ADVICE_GUARD_{violations[0]['kind']}", violations
    return reply, None, []


def _pick_engine():
    return GeminiToolCaller() if config.GEMINI_API_KEY else DeterministicEngine()


_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_SEED_NAME_DEV = {
    "anita": ("अनीता",),
    "suresh": ("सुरेश",),
    "priya": ("प्रिया",),
    "vikram": ("विक्रम",),
}
_CONFUSED_RX = re.compile(
    r"\b(?:i\s+don'?t\s+understand|confused|not\s+understanding|what\s+do\s+you\s+mean|"
    r"samajh\s+nahi\s+aa|kuch\s+samajh\s+nahi)\b|समझ\s+नहीं\s+आ|कन्फ्यूज"
)
_BARE_INT_RX = re.compile(r"^\s*(\d{1,3})\s*$")


def _check_phi_match(text: str, parsed: nlu.Parsed, pat: dict | None,
                     *, expect_reply: bool = False) -> tuple[str, str | None]:
    """Verify whether `text` / `parsed` matches the patient's name or age."""
    if not pat:
        return "NONE", None
    raw = (text or "").translate(_DEV_DIGITS)
    norm = dual_gate.normalize(raw)
    pat_name = (pat.get("name") or "").strip()
    pat_parts = [pt.lower() for pt in pat_name.split() if pt]
    first = pat_parts[0] if pat_parts else ""
    last = pat_parts[-1] if len(pat_parts) > 1 else ""

    if first:
        if re.search(rf"(?<![a-z]){re.escape(first)}(?![a-z])", norm):
            return "MATCH", "name"
        for dev in _SEED_NAME_DEV.get(first, ()):
            if dev in raw:
                return "MATCH", "name"
    if pat_name and pat_name.lower() in norm:
        return "MATCH", "name"
    if parsed.name:
        given_first = parsed.name.split()[0].lower()
        if given_first == first or (last and given_first == last):
            return "MATCH", "name"
        return "MISMATCH", "name"

    pat_age = pat.get("age")
    age_val = parsed.age
    if age_val is None and expect_reply:
        m = _BARE_INT_RX.match(raw)
        if m:
            v = int(m.group(1))
            if 0 < v <= 120:
                age_val = v
    if age_val is not None:
        if pat_age is not None and age_val == int(pat_age):
            return "MATCH", "age"
        return "MISMATCH", "age"

    if expect_reply:
        words = norm.split()
        if (1 <= len(words) <= 4
                and not (parsed.intents & (OPS | {"GREETING", "DENY", "AFFIRM", "POLICY_QUESTION"}))
                and not parsed.is_question):
            return "MISMATCH", "response"
    return "NONE", None


def _is_confused_turn(user_text: str, parsed: nlu.Parsed, reply: str, lang: str,
                      runner: ToolRunner, prev_state: str, cur_state: str, guard: str | None) -> bool:
    if cur_state != prev_state or guard is not None:
        return False
    if parsed.intents & ((OPS - {"POLICY_QUESTION"}) | {"GREETING", "DENY", "AFFIRM", "PROVIDE_DETAILS", "ARRIVED"}):
        return False
    if _CONFUSED_RX.search(dual_gate.normalize(user_text)):
        return True
    if runner.records:
        return False
    return reply == say("CLARIFY", lang)


async def _run_engine_speculative(session: sm.JourneySession, text: str, lang: str,
                                  runner: ToolRunner) -> tuple[str, str, str | None, float]:
    t_eng = time.perf_counter()
    guard: str | None = None
    if config.HYBRID_FAST_PATH and config.GEMINI_API_KEY:
        det_reply = await DeterministicEngine().run(session, text, lang, runner)
        if det_reply != say("CLARIFY", lang):
            return det_reply, "deterministic", None, round((time.perf_counter() - t_eng) * 1000, 3)

    engine = _pick_engine()
    engine_name = engine.name
    try:
        reply = await engine.run(session, text, lang, runner)
    except GeminiUnavailable as e:
        engine_name = "deterministic_fallback"
        await pii_masker.write_audit_log(session.session_id, "LLM_FALLBACK", "agent", {"error": str(e)})
        reply = await DeterministicEngine().run(session, text, lang, runner)
    if engine_name == "gemini":
        if runner.failed:
            reply, guard = say("TOOL_FALLBACK", lang), "TOOL_FAILURE"
            session.entities["pending_offer"] = {"type": "HUMAN_HANDOFF", "reason": "TOOL_FAILURE_HANDOFF"}
        elif any(r["tool"] == "retrieve_hospital_policy" and r["status"] == "OK"
                 and r["result"]["status"] == "NO_APPROVED_SOURCE" for r in runner.records) and not any(
                r["status"] == "OK" and not (r["tool"] == "retrieve_hospital_policy"
                                             and r["result"]["status"] == "NO_APPROVED_SOURCE")
                for r in runner.records):
            reply, guard = say("NO_SOURCE", lang), "NO_APPROVED_SOURCE"
    return reply, engine_name, guard, round((time.perf_counter() - t_eng) * 1000, 3)


async def handle_turn(session_id: str | None, user_text: str, channel: str = "VOICE",
                      stt_confidence: float = 1.0, *, caller_phone: str | None = None,
                      commit_reply: bool = True) -> dict:
    """One caller utterance. `commit_reply=False` (voice gateway) leaves the AGENT history row to the
    caller, which commits only the part actually spoken (barge-in)."""
    t0 = time.perf_counter()
    channel = (channel or "VOICE").upper()
    session, resumed = await sm.resolve_session(session_id, caller_phone, channel)
    prev_channel = session.last_channel
    previous_state = session.journey_state
    session.last_channel = channel
    await sm.append_turn(session.session_id, "USER", user_text, channel)

    g1_dec, heuristic, detected_lang, gate1_ms = dual_gate.gate1_fast_check(user_text)
    session.language_mode = _turn_language(session.language_mode if session.entities or session.patient_id
                                           or session.journey_state != "NEW" else None,
                                           detected_lang, user_text)
    lang = session.language_mode

    low = stt_confidence < config.LOW_CONF_THRESHOLD
    session.low_confidence_streak = session.low_confidence_streak + 1 if low else 0

    wa_user_msg = None
    if channel == "WHATSAPP" and session.patient_id:
        wa_user_msg = await sm._wa_message(
            session.patient_id, session.session_id, "PATIENT", pii_masker.mask_text(user_text) or "",
        )

    runner = ToolRunner(session, channel)
    engine_name, escalation, guard, reply = "safety_script", None, None, ""
    llm_tool_ms = 0.0

    # Pre-check non-engine guards (in-memory / read-only) before deciding on parallel Gate 2 + engine.
    in_escalated_hold = session.journey_state == "ESCALATED" and session.escalation_status in ("OPEN", "TAKEN_OVER")
    parsed_guard = nlu.parse(user_text)
    pend_phi = session.entities.get("pending_phi") if (session.patient_id and not session.phi_verified) else None

    other_pat = None
    if not pend_phi and (parsed_guard.intents & {"QUEUE_STATUS", "REPORT_STATUS", "BILLING", "RESCHEDULE", "CANCEL"}):
        other_pat = await sm.other_patient_named(user_text, session.patient_id)
        if other_pat and session.patient_id is None and parsed_guard.name:
            pat_row = await sm.patient_brief(other_pat)
            if pat_row and pat_row["name"].lower() == parsed_guard.name.lower():
                other_pat = None

    phi_needs_prompt = False
    phi_mismatch_method: str | None = None
    phi_verified_now = False
    phi_verify_method: str | None = None
    effective_text = user_text
    clear_pending_phi = False

    if session.patient_id and not session.phi_verified and not other_pat:
        pat = await sm.patient_brief(session.patient_id)
        phi_intents = parsed_guard.intents & {"BILLING", "REPORT_STATUS"}
        if pend_phi:
            match_status, match_method = _check_phi_match(user_text, parsed_guard, pat, expect_reply=True)
            if match_status == "MATCH":
                phi_verified_now = True
                phi_verify_method = match_method
                effective_text = pend_phi["text"]
                clear_pending_phi = True
            elif match_status == "MISMATCH":
                phi_mismatch_method = match_method
                clear_pending_phi = True
            elif parsed_guard.intents & (OPS | {"GREETING", "DENY", "POLICY_QUESTION"}):
                clear_pending_phi = True
            else:
                phi_needs_prompt = True
        else:
            match_status, match_method = _check_phi_match(user_text, parsed_guard, pat, expect_reply=False)
            if match_status == "MATCH":
                phi_verified_now = True
                phi_verify_method = match_method
            elif phi_intents:
                phi_needs_prompt = True

    if g1_dec is not None:
        decision = g1_dec
    elif (heuristic is not None and (heuristic["urgency"] != "NONE" or heuristic["is_medical_advice_request"])) \
            or in_escalated_hold or low or other_pat or phi_needs_prompt or phi_mismatch_method:
        # Fail-closed: run Gate 2 without launching a speculative engine.
        decision = await dual_gate.run_gate2(
            user_text, heuristic or dual_gate.gate2_heuristic(user_text), lang, gate1_ms,
        )
    else:
        # Gate 1 and local heuristic cleared: run Gate 2 and response engine concurrently, fail-closed.
        gate2_cleared = asyncio.Event()
        spec_session = copy.deepcopy(session)
        if parsed_guard.phone and not spec_session.caller_phone:
            try:
                norm_ph = normalize_phone(parsed_guard.phone)
                spec_session.entities["caller_phone"] = norm_ph
                spec_session.phone_masked = mask_phone(norm_ph)
            except Exception:
                pass
        if parsed_guard.doctor_id or parsed_guard.department:
            b = spec_session.entities.setdefault("booking", {})
            if parsed_guard.doctor_id:
                b["doctor_id"], b["department"] = parsed_guard.doctor_id, nlu.DOCTOR_DEPT[parsed_guard.doctor_id]
            elif parsed_guard.department:
                if b.get("department") != parsed_guard.department:
                    b.pop("doctor_id", None)
                b["department"] = parsed_guard.department
        if clear_pending_phi:
            spec_session.entities.pop("pending_phi", None)
        if phi_verified_now:
            spec_session.phi_verified = True
        spec_runner = ToolRunner(spec_session, channel, gate2_cleared=gate2_cleared)
        gate2_task = asyncio.create_task(
            dual_gate.run_gate2(user_text, heuristic or dual_gate.gate2_heuristic(user_text), lang, gate1_ms),
        )
        engine_task = asyncio.create_task(_run_engine_speculative(spec_session, effective_text, lang, spec_runner))

        decision = await gate2_task
        if decision.action != "ALLOW":
            if not engine_task.done():
                engine_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await engine_task
        else:
            gate2_cleared.set()
            reply, engine_name, guard, llm_tool_ms = await engine_task
            session = spec_session
            runner = spec_runner
            await runner.flush_audits()
            if engine_name == "gemini":
                if (not session.patient_id and not session.caller_phone and session.journey_state == "NEW"
                        and (parsed_guard.intents & (OPS - {"POLICY_QUESTION"}))):
                    await sm.transition(session, "VERIFYING", "no_caller_id")
                elif ("ARRIVED" in parsed_guard.intents and session.journey_state in ("BOOKED", "PRE_VISIT")
                        and any(r["tool"] == "get_queue_status" and r["status"] == "OK" for r in runner.records)):
                    await sm.transition(session, "IN_HOSPITAL", "caller_arrived")
            if phi_verified_now:
                await pii_masker.write_audit_log(
                    session.session_id, "PHI_IDENTITY_VERIFIED", "agent",
                    {"patient_id": session.patient_id, "method": phi_verify_method},
                )
            reply, med_guard, guard_findings = _output_guard(reply, lang)
            if med_guard:
                await pii_masker.write_audit_log(
                    session.session_id, "OUTPUT_GUARD_BLOCKED", "agent",
                    {"guard": med_guard, "engine": engine_name, "findings": guard_findings},
                )
            guard = guard or med_guard

            if _is_confused_turn(user_text, parsed_guard, reply, lang, runner, previous_state, session.journey_state, guard):
                same_state = session.entities.get("_confusion_state") == session.journey_state
                streak = int(session.entities.get("_confusion_streak") or 0) + 1 if same_state else 1
                session.entities["_confusion_state"] = session.journey_state
                session.entities["_confusion_streak"] = streak
                if streak >= 2:
                    session.entities["_confusion_streak"] = 0
                    escalation = await _escalate(session, "HIGH", "REPEATED_CONFUSION", user_text)
                    reply = dual_gate.fixed_script("HUMAN_TRANSFER", lang)
                    guard = "REPEATED_CONFUSION"
            else:
                session.entities["_confusion_streak"] = 0

    await pii_masker.write_audit_log(session.session_id, "SAFETY_DECISION", "dual_gate",
                                     {**decision.to_dict(), "stt_confidence": stt_confidence,
                                      "text": user_text}, decision.latency_ms)

    if decision.action == "ESCALATE":
        session.low_confidence_streak = 0
        escalation = await _escalate(session, decision.urgency, decision.reason, user_text, decision)
        reply = decision.fixed_script or ""
    elif decision.action in ("REFUSE_ADVICE", "SECURITY_BLOCK"):
        reply = decision.fixed_script or ""
    elif in_escalated_hold:
        # A human owns this journey (or is about to): the AI never resumes booking talk.
        reply = say("ESCALATED_HOLD", lang)
    elif low and session.low_confidence_streak >= config.LOW_CONF_MAX_STREAK:
        session.low_confidence_streak = 0
        escalation = await _escalate(session, "HIGH", "AUDIO_CLARITY_FALLBACK", user_text)
        reply = dual_gate.fixed_script("HUMAN_TRANSFER", lang)
    elif low:
        engine_name = "clarify"
        reply = say("ASK_REPEAT", lang)
    elif other_pat:
        await pii_masker.write_audit_log(
            session.session_id, "DATA_PROBING_BLOCKED", "agent",
            {"named_patient_id": other_pat, "intents": sorted(parsed_guard.intents)},
        )
        reply = dual_gate.fixed_script("SECURITY_BLOCK", lang)
        guard = "DATA_PROBING_BLOCKED"
    elif phi_mismatch_method:
        session.entities.pop("pending_phi", None)
        await pii_masker.write_audit_log(
            session.session_id, "PHI_IDENTITY_MISMATCH", "agent",
            {"patient_id": session.patient_id, "method": phi_mismatch_method},
        )
        reply = say("PHI_MISMATCH", lang)
        guard = "PHI_IDENTITY_MISMATCH"
    elif phi_needs_prompt:
        if not pend_phi:
            session.entities["pending_phi"] = {
                "intents": sorted(parsed_guard.intents & {"BILLING", "REPORT_STATUS"}),
                "text": pii_masker.mask_text(user_text) or user_text,
            }
        reply = say("ASK_PHI_VERIFY", lang)
        guard = "PHI_VERIFICATION_REQUIRED"

    if escalation is None:
        esc_rec = next((r for r in runner.records if r["tool"] == "escalate_to_staff" and r["status"] == "OK"), None)
        escalation = esc_rec["result"]["escalation"] if esc_rec else None

    await sm.save(session)
    if commit_reply:
        await sm.append_turn(session.session_id, "AGENT", reply, channel)

    wa_agent_msg = None
    if channel == "WHATSAPP" and session.patient_id:
        if wa_user_msg is None:
            wa_user_msg = await sm._wa_message(
                session.patient_id, session.session_id, "PATIENT", pii_masker.mask_text(user_text) or "",
            )
        if commit_reply:
            wa_agent_msg = await sm._wa_message(
                session.patient_id, session.session_id, "HOSPITAL", pii_masker.mask_text(reply) or "",
            )

    events = []
    if wa_user_msg is not None:
        events.append({**wa_user_msg, "kind": "WHATSAPP_USER_MESSAGE", "for_caller": True})
    kinds = dict(runner.whatsapp_ids)
    for m in await sm.get_whatsapp_messages([mid for mid, _ in runner.whatsapp_ids]):
        events.append({**m, "kind": kinds.get(m["id"]), "for_caller": m["patient_id"] == session.patient_id})
    if wa_agent_msg is not None:
        events.append({**wa_agent_msg, "kind": "WHATSAPP_AGENT_REPLY", "for_caller": True})

    total_ms = round((time.perf_counter() - t0) * 1000, 3)
    latency = {
        "gate1_ms": decision.gate1_ms if decision.gate2_ms is not None else decision.latency_ms,
        "gate2_ms": decision.gate2_ms,
        "safety_ms": decision.latency_ms,
        "llm_tool_ms": llm_tool_ms,
        "tools_ms": runner.tools_ms,
        "total_ms": total_ms,
    }
    await pii_masker.write_audit_log(
        session.session_id, "AGENT_REPLY", engine_name,
        {"reply": reply, "journey_state": session.journey_state, "guard": guard,
         "tools": [r["tool"] for r in runner.records], "citations": [c["doc_id"] for c in runner.citations],
         "latency": latency}, total_ms,
    )
    result: dict[str, Any] = {
        "session_id": session.session_id,
        "resumed": resumed,
        "channel": channel,
        "previous_channel": prev_channel,
        "reply_text": reply,
        "reply_committed": commit_reply,
        "language": lang,
        "previous_state": previous_state,
        "journey_state": session.journey_state,
        "engine": engine_name,
        "guard": guard,
        "tool_calls": runner.records,
        "citations": runner.citations,
        "safety_decision": decision.to_dict(),
        "escalation": escalation,
        "whatsapp_events": events,
        "latency_breakdown_ms": latency,
        "session": session.public(),
    }
    return result
