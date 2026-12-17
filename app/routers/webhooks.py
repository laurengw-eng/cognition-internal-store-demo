"""Warehouse webhook: tracking numbers and stock counts. Protected by a shared secret header.

The secret comes from WAREHOUSE_WEBHOOK_SECRET. If it is not set, every call is refused (503).
An event with an event_id that was already processed returns 200 'already_processed' (services/webhooks.py).
"""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import utcnow
from app.deps import get_session, get_settings
from app.errors import ApiError
from app.schemas import WarehouseEventIn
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
