"""People team: employees, sizes sheet import, onboarding, starter kits and tasks.

Roles (DECISIONS.md, 'Added 17 Dec 2026 (onboarding)'):
  People team: every employee row, the sheet import, the onboarding list, kit decisions, check-offs.
  Manager: headcount and counts by size for their own team. No names, emails or ids.
  Member: their own sizes only (GET /api/me/sizes, in routers/me.py).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import ORDER_KIND_KIT, ROLE_MANAGER, ROLE_PEOPLE_TEAM, TASK_OPEN
from app.db import utcnow
from app.deps import get_session, get_settings, get_warehouse, require_roles
from app.errors import ApiError
from app.models import Employee, OnboardingTodo, Order, PeopleTask, User
from app.schemas import KitOverrideIn
from app.services import onboarding
from app.services.batch import build_headcount
from app.services.sizes_sheet import SheetError, import_sizes_sheet
from app.views import employee_out, onboarding_out, order_out, task_out

router = APIRouter(prefix="/admin", tags=["people team"])

PEOPLE_ONLY = require_roles(ROLE_PEOPLE_TEAM)
MANAGER_OR_PEOPLE = require_roles(ROLE_MANAGER, ROLE_PEOPLE_TEAM)


@router.get("/employees")
def list_employees(user: User = Depends(PEOPLE_ONLY), session: Session = Depends(get_session)) -> list[dict]:
    """Every employee row, with names and sizes. People team only."""
    return [employee_out(e) for e in session.scalars(select(Employee).order_by(Employee.id))]


@router.get("/headcount")
def headcount(user: User = Depends(MANAGER_OR_PEOPLE), session: Session = Depends(get_session)) -> list[dict]:
    """Headcount and counts by size. A manager gets their own team only. No names or emails."""
    team = user.team if user.role == ROLE_MANAGER else None
    return build_headcount(session, team=team)


@router.post("/sizes/import")
async def import_sizes(
    request: Request,
    source_name: str = Query(default="sizes sheet export", max_length=200),
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
) -> dict:
    """Import the sizes sheet. The body is the sheet as CSV text (text/csv).

    STUB: the real sheet is an Excel workbook. An Apps Script or Power Query export would post its CSV here.
    """
    raw = await request.body()
    if not raw.strip():
        raise ApiError(422, {"message": "Send the sheet as CSV text in the request body."})
    try:
        summary = import_sizes_sheet(session, raw=raw, source_name=source_name, now=utcnow())
    except SheetError as problem:
        raise ApiError(422, {"message": str(problem)}) from problem
    return {
        "created": summary.created,
        "rows": summary.rows,
        "added": summary.added,
        "updated": summary.updated,
        "kept_newer": summary.kept_newer,
        "sizes_withheld": summary.sizes_withheld,
        "consent_withdrawn": summary.consent_withdrawn,
        "message": None if summary.created else "This exact file was imported before. Nothing changed.",
    }


@router.get("/onboarding")
def list_onboarding(
    status: Literal["open", "appropriately_onboarded", "all"] = "open",
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
) -> list[dict]:
    stmt = select(OnboardingTodo).order_by(OnboardingTodo.start_date, OnboardingTodo.id)
    if status != "all":
        stmt = stmt.where(OnboardingTodo.status == status)
    out = []
    for todo in session.scalars(stmt):
        open_tasks = session.scalar(
            select(func.count(PeopleTask.id)).where(PeopleTask.onboarding_todo_id == todo.id, PeopleTask.status == TASK_OPEN)
        )
        out.append(onboarding_out(todo, open_tasks or 0))
    return out


@router.post("/onboarding/{todo_id}/check-off")
def check_off_onboarding(todo_id: int, user: User = Depends(PEOPLE_ONLY), session: Session = Depends(get_session)) -> dict:
    todo = session.get(OnboardingTodo, todo_id)
    if todo is None:
        raise ApiError(404, {"message": "Onboarding to-do not found."})
    todo = onboarding.check_off_onboarding(session, todo, now=utcnow())
    return onboarding_out(todo, 0)


@router.get("/tasks")
def list_tasks(
    status: Literal["open", "done", "cancelled", "all"] = "open",
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
) -> list[dict]:
    stmt = select(PeopleTask).order_by(PeopleTask.due_date, PeopleTask.id)
    if status != "all":
        stmt = stmt.where(PeopleTask.status == status)
    return [task_out(t) for t in session.scalars(stmt)]


@router.post("/tasks/{task_id}/check-off")
def check_off_task(task_id: int, user: User = Depends(PEOPLE_ONLY), session: Session = Depends(get_session)) -> dict:
    task = session.get(PeopleTask, task_id)
    if task is None:
        raise ApiError(404, {"message": "Task not found."})
    return task_out(onboarding.check_off_task(session, task, user=user, now=utcnow()))


def _kit(session: Session, order_id: int) -> Order:
    order = session.get(Order, order_id)
    if order is None or order.kind != ORDER_KIND_KIT:
        raise ApiError(404, {"message": "Starter kit not found."})
    return order


@router.post("/starter-kits/{order_id}/approve")
def approve_kit(
    order_id: int,
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    warehouse=Depends(get_warehouse),
) -> dict:
    """Approve a draft kit: stock is reserved and the ledger is charged. Nothing ships until the task is done."""
    order = onboarding.approve_kit(
        session, _kit(session, order_id), approver=user, now=utcnow(), settings=settings, warehouse=warehouse
    )
    return order_out(order, user, settings)


@router.post("/starter-kits/{order_id}/override")
def override_kit(
    order_id: int,
    body: KitOverrideIn,
    user: User = Depends(PEOPLE_ONLY),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    warehouse=Depends(get_warehouse),
) -> dict:
    """Override a draft kit's office, fulfilment or ship-by date, with a required note. The kit stays approvable.

    The People team can override a kit but cannot decline it (first-principles.md section 24, item 2).
    """
    order = onboarding.override_kit(
        session, _kit(session, order_id), user=user, body=body, now=utcnow(), settings=settings, warehouse=warehouse
    )
    return order_out(order, user, settings)
