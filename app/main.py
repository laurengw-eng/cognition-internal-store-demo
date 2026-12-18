"""FastAPI application. Run with: uvicorn app.main:app --reload

Tables are created at startup. Demo data comes from `python seed.py`.
"""

from __future__ import annotations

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
from app.routers import admin, cart, gifting, help, me, orders, people, products, webhooks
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


def create_app(database_url: str | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    engine = make_engine(database_url or settings.database_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        init_db(engine)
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

    api_routers = (products, cart, orders, help, gifting, me, admin, people, webhooks)
    for module in api_routers:
        app.include_router(module.router, prefix="/api")

    @app.get("/healthz", tags=["meta"])
    def healthz() -> dict:
        return {"status": "ok"}

    # Demo pages at /. Mounted last so every /api and /healthz route above is matched first.
    app.mount("/", DemoPages(directory=WEB_DIR, html=True), name="web")

    return app


app = create_app()
