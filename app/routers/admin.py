"""People team admin. Roles: KPIs and stock for managers and the People team; spend, the office batch
for the People team only; flags (for visibility) for managers (their team) and the People team (all). See DECISIONS.md."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import ROLE_MANAGER, ROLE_PEOPLE_TEAM
from app.db import utcnow
from app.deps import get_session, get_settings, require_roles
from app.errors import ApiError
from app.models import Flag, Order, ReconciliationItem, User
from app.schemas import ReconciliationDecisionIn
from app.services import reconciliation
from app.services.batch import build_office_batch
from app.services.kpis import kpis, month_over_month_pct, spend_funding_report, spend_report, stock_board
from app.views import admin_order_out, flag_out, order_out, reconciliation_out

router = APIRouter(prefix="/admin", tags=["people team admin"])

MANAGER_OR_PEOPLE = require_roles(ROLE_MANAGER, ROLE_PEOPLE_TEAM)
PEOPLE_ONLY = require_roles(ROLE_PEOPLE_TEAM)


@router.get("/kpis")
def get_kpis(
    user: User = Depends(MANAGER_OR_PEOPLE),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    return kpis(session, settings, utcnow(), user.role)


@router.get("/spend")
def get_spend(
    period: Literal["month", "year"] = "month",
    as_of: date | None = Query(default=None, description="Any day in the month or year; default today"),
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
) -> dict:
    moment = datetime.combine(as_of, time(12)) if as_of else utcnow()
    report = spend_report(session, period, moment)
    if period == "month":
        report["month_over_month_increase_pct"] = month_over_month_pct(session, moment)
    return report


@router.get("/spend/funding")
def get_spend_funding(
    period: Literal["month", "year"] = "month",
    as_of: date | None = Query(default=None, description="Any day in the month or year; default today"),
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
) -> dict:
    """Spend split by budget: company-funded (starter kits) and team-funded. People team only."""
    moment = datetime.combine(as_of, time(12)) if as_of else utcnow()
    return spend_funding_report(session, period, moment)


@router.get("/stock")
def get_stock(
    user: User = Depends(MANAGER_OR_PEOPLE),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[dict]:
    """Sorted: out of stock, then low stock, then in stock."""
    return stock_board(session, settings, utcnow())


@router.get("/orders")
def list_all_orders(
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[dict]:
    """Every order across the store, newest first, read-only. Each row adds who placed it (`placed_by`, null for a
    starter kit drafted by onboarding). People team only: managers see counts, not orders (DECISIONS.md, roles)."""
    placers = {u.id: u for u in session.scalars(select(User))}
    stmt = select(Order).order_by(Order.created_at.desc(), Order.id.desc())
    rows = []
    for order in session.scalars(stmt).all():
        row = order_out(order, user, settings)
        placer = placers.get(order.placed_by_id) if order.placed_by_id else None
        row["placed_by"] = {"name": placer.name, "email": placer.email} if placer else None
        rows.append(row)
    return rows


@router.get("/flags")
def list_flags(
    user: User = Depends(MANAGER_OR_PEOPLE),
    session: Session = Depends(get_session),
) -> list[dict]:
    """Flags for visibility. The People team sees every flag. A manager sees, read-only, flags for their own team."""
    stmt = select(Flag).join(Order, Order.id == Flag.order_id).order_by(Flag.created_at.desc())
    if user.role == ROLE_MANAGER:
        stmt = stmt.where(Order.sender_team == user.team)
    return [flag_out(f, user) for f in session.scalars(stmt).all()]


@router.get("/orders/{order_id}")
def get_order_detail(
    order_id: int,
    user: User = Depends(MANAGER_OR_PEOPLE),
    session: Session = Depends(get_session),
) -> dict:
    """One order for a flag's detail page, read only. A manager sees only orders from their own team, without the
    street address; the People team sees every order, with it. Members are refused by the role check."""
    order = session.get(Order, order_id)
    if order is None:
        raise ApiError(404, {"message": "Order not found."})
    if user.role == ROLE_MANAGER and order.sender_team != user.team:
        raise ApiError(403, {"message": "You can only see orders from your own team."})
    return admin_order_out(order, user)


@router.get("/batch")
def get_batch(
    office: str = Query(min_length=1, description="Office name, e.g. San Francisco"),
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Pre-filled office batch from the sizes import. Personal data: People team only."""
    return build_office_batch(
        session,
        office_name=office,
        now=utcnow(),
        stale_days=settings.stale_headcount_days,
    )


@router.get("/reconciliations")
def list_reconciliations(
    status: Literal["open", "approved", "declined", "all"] = "open",
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
) -> list[dict]:
    """Warehouse updates held for the People team: conflicting events and replaced tracking numbers (section 14)."""
    stmt = select(ReconciliationItem).order_by(ReconciliationItem.created_at.desc(), ReconciliationItem.id.desc())
    if status != "all":
        stmt = stmt.where(ReconciliationItem.status == status)
    return [reconciliation_out(item) for item in session.scalars(stmt).all()]


@router.post("/reconciliations/{item_id}/decide")
def decide_reconciliation(
    item_id: int,
    body: ReconciliationDecisionIn,
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
) -> dict:
    """Approve a replaced tracking number (this sends its tracking emails) or decline it. Nothing is sent before this."""
    item = session.get(ReconciliationItem, item_id)
    if item is None:
        raise ApiError(404, {"message": "Reconciliation item not found."})
    item = reconciliation.decide(
        session,
        item,
        decider_id=user.id,
        decision=body.decision,
        note=body.note,
        now=utcnow(),
    )
    return reconciliation_out(item)
