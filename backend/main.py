"""NivaranDesk FastAPI entrypoint. Bind 0.0.0.0:$PORT on Render."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api.routes import router
from backend.budget.ledger import InMemoryBudgetStore, PostgresBudgetStore
from backend.budget.providers import DraftingChain
from backend.config import Settings, get_settings
from backend.credits.cache import InMemoryCache, PostgresCache
from backend.credits.meter import InMemoryCreditStore, PostgresCreditStore
from backend.credits.rate_limit import InMemoryRateLimiter, PostgresRateLimiter
from backend.db import close_pool, connect_pool
from backend.rag.retrieve import InMemoryCorpus, PostgresCorpus, RetrievedChunk

SEED_HINT = Path(__file__).resolve().parent.parent / "corpus" / "seed"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings
    pool = await connect_pool(settings)
    app.state.pool = pool
    app.state.feedback_mem = []
    app.state.events_mem = {}

    if pool is not None:
        app.state.corpus = PostgresCorpus(pool)
        app.state.credits = PostgresCreditStore(
            pool,
            device_limit=settings.device_pack_limit,
            ip_limit=settings.ip_pack_limit,
            followup_limit=settings.followups_per_pack,
        )
        app.state.budget = PostgresBudgetStore(pool, cap_inr=settings.budget_inr)
        app.state.rate_limiter = PostgresRateLimiter(pool)
        app.state.cache = PostgresCache(pool)
    else:
        corpus = InMemoryCorpus()
        # Load seed JSON so /gate still returns citations in local/dev without Neon.
        try:
            from ingest.loader import load_seed_chunks

            corpus.chunks = load_seed_chunks(SEED_HINT)
        except Exception:
            corpus.chunks = []
        app.state.corpus = corpus
        app.state.credits = InMemoryCreditStore(
            device_limit=settings.device_pack_limit,
            ip_limit=settings.ip_pack_limit,
            followup_limit=settings.followups_per_pack,
        )
        app.state.budget = InMemoryBudgetStore(cap_inr=settings.budget_inr)
        app.state.rate_limiter = InMemoryRateLimiter()
        app.state.cache = InMemoryCache()

    app.state.gemini = DraftingChain(settings, app.state.budget)
    yield
    await close_pool(pool)


def create_app(settings: Settings | None = None) -> FastAPI:
    get_settings.cache_clear()
    if settings is not None:
        get_settings.cache_clear()

        def _override() -> Settings:
            return settings

        # Tests inject settings via app.state after create_app().
        _ = _override

    application = FastAPI(
        title="NivaranDesk",
        version="0.2.0",
        description=(
            "Independent informational drafting tool for EPFO and RBI RB-IOS 2026 grievances. "
            "Not legal advice. Not affiliated with EPFO or RBI."
        ),
        lifespan=lifespan,
    )
    cfg = settings or get_settings()
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Device-Id", "Authorization"],
    )
    application.include_router(router)

    @application.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        from fastapi import HTTPException as FastAPIHTTPException
        from starlette.exceptions import HTTPException as StarletteHTTPException

        if isinstance(exc, FastAPIHTTPException | StarletteHTTPException):
            return JSONResponse(
                status_code=exc.status_code,
                content={"detail": exc.detail},
                headers=getattr(exc, "headers", None) or {},
            )
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Internal error. No user identifiers were logged.",
                "disclaimer": (
                    "NivaranDesk is an independent informational drafting tool, not legal advice, "
                    "and is not affiliated with EPFO or RBI."
                ),
            },
        )

    return application


app = create_app()


# Imported by tests that build fixture chunks.
__all__ = ["app", "create_app", "RetrievedChunk"]
