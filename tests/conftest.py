"""Fixtures: a fresh in-memory database with the catalogue, and a test client.

Every test gets its own database. Nothing here touches merch.db.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from seed import seed_catalogue
from tests.support import ONBOARDING_SECRET, TEST_SECRET


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url="sqlite://",
        warehouse_webhook_secret=TEST_SECRET,
        onboarding_webhook_secret=ONBOARDING_SECRET,
    )


@pytest.fixture
def app(settings: Settings):
    application = create_app("sqlite://", settings)
    return application


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        with app.state.session_factory() as session:
            seed_catalogue(session)
        yield test_client


@pytest.fixture
def db(app):
    session = app.state.session_factory()
    try:
        yield session
    finally:
        session.close()
