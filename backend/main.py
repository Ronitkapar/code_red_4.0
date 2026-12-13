"""ArogyaDesk AI backend entrypoint.

Run from backend/:  uvicorn main:app --reload --port 8000
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import config
import seed
from admin.router import router as admin_router
from agent.router import router as agent_router
from eval.router import router as eval_router
from hms.common import HMSError
from hms.router import router as hms_router
from rag.router import router as rag_router
from voice import providers
from voice.gateway import router as voice_router
from voice.supervisor import router as supervisor_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    await seed.ensure_seeded()
    yield


app = FastAPI(title="ArogyaDesk AI", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HMSError)
async def hms_error_handler(_: Request, exc: HMSError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.code, "message": exc.message, **exc.extra},
    )


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "arogyadesk-backend",
        "faults": dict(config.faults()),
        "sarvam_stt_enabled": bool(providers.get_stt().available_stt),
        "providers": providers.provider_names(),
    }


app.include_router(hms_router)
app.include_router(admin_router)
app.include_router(rag_router)
app.include_router(agent_router)
app.include_router(voice_router)
app.include_router(supervisor_router)
app.include_router(eval_router)
