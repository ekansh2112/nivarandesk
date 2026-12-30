from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

# Force offline settings before the app is imported.
os.environ.setdefault("CREDIT_SALT", "test-salt")
os.environ.pop("DATABASE_URL", None)
# Remember whether a Gemini key was supplied, then remove it so offline tests can
# never call Gemini. Opt-in live scenario tests read this flag (never the key).
os.environ["NIVARANDESK_GEMINI_KEY_SUPPLIED"] = "1" if os.environ.get("GEMINI_API_KEY") else "0"
os.environ.pop("GEMINI_API_KEY", None)
for _k in ("GEMINI_DRAFT_KEY_1", "GEMINI_DRAFT_KEY_2", "TRISTACK_API_KEY", "GEMINI_API_KEYS", "GEMINI_EMBEDDING_FALLBACK_KEY"):
    os.environ.pop(_k, None)
for _k in [k for k in os.environ if k.upper().startswith("GEMINI_DRAFT_KEY_")]:
    os.environ.pop(_k)


@pytest.fixture(scope="session")
def client() -> TestClient:
    from backend.config import get_settings
    from backend.main import app

    get_settings.cache_clear()
    with TestClient(app) as tc:
        yield tc


@pytest.fixture()
def isolated_credits(client: TestClient):
    """Fresh in-memory credit + budget stores per test that needs them."""
    from backend.budget.ledger import InMemoryBudgetStore
    from backend.credits.meter import InMemoryCreditStore
    from backend.credits.rate_limit import InMemoryRateLimiter

    client.app.state.credits = InMemoryCreditStore()
    client.app.state.budget = InMemoryBudgetStore(cap_inr=750)
    client.app.state.rate_limiter = InMemoryRateLimiter()
    return client
