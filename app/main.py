"""FastAPI application. Run with: uvicorn app.main:app --reload

Tables are created at startup. Demo data comes from `python seed.py`.
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import JSONResponse as StarletteJSONResponse

from app.config import Settings, load_settings
from app.db import init_db, make_engine, make_session_factory
from app.errors import ApiError
from app.routers import admin, cart, flags, gifting, help, me, orders, people, products, webhooks
from app.services.warehouse import STUB_LEAD_TIMES, StubWarehouseClient

# The clickable demo pages (plain HTML, CSS and JavaScript). They call /api; see web/README.md.
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class DemoPages(StaticFiles):
    """Serves the demo pages, but answers unknown /api and /healthz paths with 404, not 405."""

    async def __call__(self, scope, receive, send):  # type: ignore[override]
        if scope.get("path", "").startswith(("/api", "/healthz")):
            await StarletteJSONResponse({"message": "Not found."}, status_code=404)(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


def _seed_demo_if_empty(engine, settings: Settings) -> None:
    """On the hosted demo (DEMO_SEED=1), a fresh database is seeded when the server starts.

    Vercel gives each server instance its own /tmp database, so the demo data is loaded again
    for every new instance. Off by default, so tests and local runs are unchanged.
    """
    if os.environ.get("DEMO_SEED") != "1":
        return
    from sqlalchemy import func, select

    from app.db import reset_db
    from app.models import Product, User

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from seed import seed_all  # the same demo data as `python seed.py`

    factory = make_session_factory(engine)
    with factory() as session:
        complete = session.scalar(select(func.count(Product.id))) and session.scalar(select(func.count(User.id)))
    if complete:
        return
    # Missing products or demo users (a partly seeded database): start clean, then seed.
    reset_db(engine)
    with factory() as session:
        seed_all(session, settings)
        session.commit()


def create_app(database_url: str | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    engine = make_engine(database_url or settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        init_db(engine)
        _seed_demo_if_empty(engine, settings)
        yield
        engine.dispose()

    app = FastAPI(
        title="Cognition internal merch store (demo backend)",
        version="0.1.0",
        description="Demo backend. Stubs: auth (header), warehouse, outbox delivery, help chat, shipping. See README.md.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    # STUB warehouse API. Replace with the vendor's client behind the WarehouseClient interface.
    app.state.warehouse = StubWarehouseClient(lead_times=STUB_LEAD_TIMES)

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.body)

    api_routers = (products, cart, orders, help, gifting, me, admin, people, webhooks, flags)
    for module in api_routers:
        app.include_router(module.router, prefix="/api")

    @app.get("/healthz", tags=["meta"])
    def healthz() -> dict:
        return {"status": "ok"}

    # Demo pages at /. Mounted last so every /api and /healthz route above is matched first.
    app.mount("/", DemoPages(directory=WEB_DIR, html=True), name="web")

    return app


app = create_app()
