"""Warehouse webhook: tracking numbers and stock counts. Protected by a shared secret header.

The secret comes from WAREHOUSE_WEBHOOK_SECRET. If it is not set, every call is refused (503).
"""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import get_session, get_settings
from app.errors import ApiError
from app.schemas import TrackingEventIn, WarehouseEventIn
from app.services.tracking import apply_stock_update, apply_tracking, find_order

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

    if isinstance(body, TrackingEventIn):
        order = find_order(session, order_ref=body.order_ref)
        if order is None:
            raise ApiError(404, {"message": f"Unknown order: {body.order_ref}"})
        sent = apply_tracking(session, order=order, tracking_number=body.tracking_number, carrier=body.carrier)
        return {"result": "tracking_recorded", "order_ref": order.ref, "messages_recorded": len(sent)}

    variant = apply_stock_update(
        session,
        sku=body.sku,
        on_hand=body.on_hand,
        lead_time_days=body.lead_time_days,
        source="webhook",
    )
    return {"result": "stock_recorded", "sku": variant.sku, "on_hand": variant.on_hand}
