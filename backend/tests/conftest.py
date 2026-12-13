import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture(autouse=True)
def offline_llm(monkeypatch):
    """Never call external AI APIs from tests: Gate 2 uses its deterministic heuristic."""
    import config

    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "SARVAM_API_KEY", "")
    monkeypatch.setattr(config, "HYBRID_FAST_PATH", False)


@pytest.fixture
async def client(tmp_path, monkeypatch):
    """Fresh, seeded temp DB per test + in-process ASGI client."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    import httpx

    import seed
    from main import app

    await seed.reset_and_seed()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
