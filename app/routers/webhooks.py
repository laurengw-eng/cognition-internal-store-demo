"""Warehouse webhook: tracking numbers and stock counts. Protected by a shared secret header.

The secret comes from WAREHOUSE_WEBHOOK_SECRET. If it is not set, every call is refused (503).
An event_id already processed returns 200 'duplicate' when the details are identical, and 409 when they differ,
with a reconciliation item for the People team and the warehouse (services/webhooks.py, first-principles.md section 14).
"""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import utcnow
from app.deps import get_session, get_settings, get_warehouse
from app.errors import ApiError
from app.schemas import OnboardingEventIn, WarehouseEventIn
from app.services.onboarding import handle_onboarding_event
from app.services.webhooks import handle_warehouse_event

router = APIRouter(tags=["warehouse"])


@router.post("/webhooks/warehouse")
def warehouse_event(
    body: WarehouseEventIn,
    x_warehouse_secret: str | None = Header(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    if not settings.warehouse_webhook_secret:
        raise ApiError(503, {"message": "Warehouse webhook is not configured (set WAREHOUSE_WEBHOOK_SECRET)."})
    if not x_warehouse_secret or not hmac.compare_digest(x_warehouse_secret, settings.warehouse_webhook_secret):
        raise ApiError(401, {"message": "Wrong or missing X-Warehouse-Secret."})
    return handle_warehouse_event(session, body, now=utcnow())


@router.post("/webhooks/onboarding")
def onboarding_event(
    body: OnboardingEventIn,
    x_onboarding_secret: str | None = Header(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    warehouse=Depends(get_warehouse),
) -> dict:
    """An onboarding event from the HR system. Idempotent on event_id (services/onboarding.py).

    STUB sender: the HR system's real connection is not built. Header X-Onboarding-Secret.
    """
    if not settings.onboarding_webhook_secret:
        raise ApiError(503, {"message": "Onboarding webhook is not configured (set ONBOARDING_WEBHOOK_SECRET)."})
    if not x_onboarding_secret or not hmac.compare_digest(x_onboarding_secret, settings.onboarding_webhook_secret):
        raise ApiError(401, {"message": "Wrong or missing X-Onboarding-Secret."})
    return handle_onboarding_event(session, body, now=utcnow(), settings=settings, warehouse=warehouse)
