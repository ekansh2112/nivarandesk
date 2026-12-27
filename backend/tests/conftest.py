from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

# Force offline settings before the app is imported.
os.environ.setdefault("CREDIT_SALT", "test-salt")
os.environ.pop("DATABASE_URL", None)
os.environ.pop("GEMINI_API_KEY", None)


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
