"""REST surface for the mock HMS tools (/api/hms/*)."""
from __future__ import annotations

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from hms import service

router = APIRouter(prefix="/api/hms", tags=["hms"])


class RegisterPatientIn(BaseModel):
    name: str = Field(min_length=1)
    phone: str
    age: int | None = Field(default=None, ge=0, le=120)
    abha_id: str | None = None
    payer_type: str | None = None


class BookAppointmentIn(BaseModel):
    patient_id: str
    slot_id: str | None = None
    doctor_id: str | None = None
    slot_time: str | None = Field(default=None, description="'HH:MM' (seed date) or 'YYYY-MM-DDTHH:MM'")
    reason: str | None = None
    prep_instructions: str | None = None
    idempotency_key: str | None = None
    session_id: str | None = None
    channel: str = "VOICE"


class RescheduleIn(BaseModel):
    new_slot_id: str | None = None
    new_slot_time: str | None = None
    new_doctor_id: str | None = None


class EscalationIn(BaseModel):
    urgency: str = Field(description="HIGH | CRITICAL")
    reason: str
    summary: str
    session_id: str | None = None
    patient_id: str | None = None
    entities: dict | None = None


@router.get("/patients")
async def patient_lookup(phone: str | None = None, abha: str | None = None):
    return await service.patient_lookup(phone=phone, abha=abha)


@router.post("/patients")
async def register_patient(body: RegisterPatientIn, response: Response):
    result = await service.register_patient(**body.model_dump())
    response.status_code = 201 if result["status"] == "CREATED" else 200
    return result


@router.get("/slots")
async def check_availability(dept: str | None = None, doctor_id: str | None = None,
                             date: str | None = None, after: str | None = None):
    return await service.check_availability(dept=dept, doctor_id=doctor_id, date=date, after=after)


@router.post("/appointments")
async def book_appointment(body: BookAppointmentIn, response: Response):
    result = await service.book_appointment(**body.model_dump())
    response.status_code = 200 if result["idempotent_replay"] else 201
    return result


@router.patch("/appointments/{appointment_id}")
async def reschedule_appointment(appointment_id: str, body: RescheduleIn):
    return await service.reschedule_appointment(appointment_id, **body.model_dump())


@router.delete("/appointments/{appointment_id}")
async def cancel_appointment(appointment_id: str, patient_id: str | None = None, reason: str | None = None):
    return await service.cancel_appointment(appointment_id, patient_id=patient_id, reason=reason)


@router.get("/queue")
async def get_queue_status(appointment_id: str):
    return await service.get_queue_status(appointment_id)


@router.get("/records/{patient_id}")
async def get_billing_and_report_status(patient_id: str):
    return await service.get_billing_and_report_status(patient_id)


@router.post("/escalations", status_code=201)
async def escalate_to_staff(body: EscalationIn):
    return await service.escalate_to_staff(**body.model_dump())
