"""Onboarding: the onboarding webhook, starter kits and the People team's tasks.

Owner's instruction (17 Dec 2026), recorded in DECISIONS.md under 'Added 17 Dec 2026 (onboarding)':
  - Every onboarding event stores the employee and an onboarding to-do.
  - Sizes are stored, and a starter kit is drafted, only when the employee consented.
  - The draft is not charged or shipped until the People team approves it.
  - Work back from the start date: ship-by = start date minus (processing + lead time).
  - If the employee's office holds the whole kit, assemble it on site and ping the People team.
    Otherwise create a 'Ship kit by <date>' task.
  - Checking off the kit's task marks the onboarding to-do 'appropriately_onboarded'.

A kit is a standard Order with kind 'starter_kit'. It reserves nothing and writes no ledger entry
until it is approved; approval reserves stock and writes the charges.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import (
    APPAREL_SIZES,
    CHANNEL_PEOPLE_TEAM,
    FULFIL_ON_SITE,
    FULFIL_SHIP,
    KIT_CONTENTS,
    KIT_TASK_KINDS,
    ONE_SIZE,
    ORDER_DECLINED,
    ORDER_DRAFT_PENDING,
    ORDER_KIND_KIT,
    ORDER_PLACED,
    ORDER_SHIPPED,
    ROLE_PEOPLE_TEAM,
    TASK_ASSEMBLE_ON_SITE,
    TASK_CANCELLED,
    TASK_DONE,
    TASK_OPEN,
    TASK_SHIP_KIT,
    TODO_DONE,
    TODO_OPEN,
)
from app.db import utcnow
from app.errors import ApiError
from app.models import Employee, Office, OnboardingTodo, Order, OrderLine, PeopleTask, Product, User, Variant
from app.schemas import OnboardingEventIn
from app.services import ledger, outbox
from app.services.business_days import countries_for
from app.services.orders import assign_ref
from app.services.shipping import kit_ship_by
from app.services.stock import in_stock_message, office_available, reserve, reserve_office
from app.services.warehouse import WarehouseClient
from app.services.webhooks import process_once

ACTIVE_KIT_STATUSES = (ORDER_DRAFT_PENDING, ORDER_PLACED, ORDER_SHIPPED)
NOT_DRAFTED = "not_drafted"


# ---- lookups ------------------------------------------------------------------------------


def find_office(session: Session, name: str) -> Office | None:
    return session.scalar(select(Office).where(func.lower(Office.name) == name.strip().lower()))


def restock_lead_times(warehouse: WarehouseClient, lines: list[tuple[Variant, int]]) -> dict[str, int | None]:
    """Restock lead time per SKU, asked of the warehouse API now. None means the API has no figure.

    Owner's answer 2 (17 Dec 2026): the figure is pulled from the warehouse API, never kept as a manual figure.
    """
    return {variant.sku: warehouse.lead_time_days(variant.sku) for variant, _ in lines}


def _countries(settings: Settings, office: Office) -> tuple[str, ...]:
    """Holidays that count for a kit to this office: the origin's and the office's country."""
    return countries_for(settings.origin_country, office.country or settings.origin_country)


def kit_lines(session: Session, employee: Employee) -> list[tuple[Variant, int]]:
    """The kit's variants for this employee's sizes. One of each item."""
    lines: list[tuple[Variant, int]] = []
    for item in KIT_CONTENTS:
        size = ONE_SIZE if item["size_field"] is None else getattr(employee, item["size_field"])
        variant = session.scalar(
            select(Variant)
            .join(Product, Product.id == Variant.product_id)
            .where(Product.name == item["product"], Variant.colour == item["colour"], Variant.size == size)
        )
        if variant is None:
            raise ApiError(422, {"message": f"No {item['product']} ({item['colour']}) in size {size} in the catalogue."})
        lines.append((variant, 1))
    return lines


def _active_kit(session: Session, employee: Employee) -> Order | None:
    return session.scalar(
        select(Order)
        .where(Order.employee_id == employee.id, Order.kind == ORDER_KIND_KIT, Order.status.in_(ACTIVE_KIT_STATUSES))
        .order_by(Order.id.desc())
        .limit(1)
    )


def _open_tasks(session: Session, **filters: Any) -> list[PeopleTask]:
    stmt = select(PeopleTask).where(PeopleTask.status == TASK_OPEN)
    for column, value in filters.items():
        stmt = stmt.where(getattr(PeopleTask, column) == value)
    return list(session.scalars(stmt))


def _cancel_open_tasks(session: Session, *, order_id: int) -> None:
    for task in _open_tasks(session, order_id=order_id):
        task.status = TASK_CANCELLED


# ---- consent ------------------------------------------------------------------------------


def withdraw_consent(session: Session, employee: Employee, *, now: datetime) -> None:
    """Consent is off: the employee's sizes are removed, and an unapproved kit is declined.

    A kit already approved is left as it is; the People team decides what to do with it (DECISIONS.md).
    Writes without committing; the caller commits.
    """
    employee.consent = False
    employee.t_shirt_size = None
    employee.hoodie_size = None
    draft = session.scalar(
        select(Order).where(
            Order.employee_id == employee.id, Order.kind == ORDER_KIND_KIT, Order.status == ORDER_DRAFT_PENDING
        )
    )
    if draft is not None:
        draft.status = ORDER_DECLINED
        draft.rejection_reason = "Consent to use sizes was withdrawn."
        _cancel_open_tasks(session, order_id=draft.id)


# ---- kit drafts ---------------------------------------------------------------------------


def _draft_kit(
    session: Session,
    *,
    employee: Employee,
    todo: OnboardingTodo,
    office: Office,
    order: Order | None,
    now: datetime,
    settings: Settings,
    warehouse: WarehouseClient,
) -> Order:
    """Create (or rebuild, when the start date or sizes changed) the draft kit and its one task."""
    start = todo.start_date
    lines = kit_lines(session, employee)
    on_site = all(office_available(session, office.id, variant.sku) >= qty for variant, qty in lines)
    figures = restock_lead_times(warehouse, lines)
    unknown = sorted(sku for sku, days in figures.items() if days is None)
    ship_by = None
    if not on_site and not unknown:
        ship_by = kit_ship_by(start, [days for days in figures.values() if days is not None], settings, _countries(settings, office))

    fields = {
        "status": ORDER_DRAFT_PENDING,
        "recipient_name": employee.name,
        "recipient_contact": employee.email or settings.people_team_email,
        "recipient_address": office.address if on_site else "To confirm with the new starter",
        "recipient_city": office.name if on_site else "To confirm",
        "recipient_location_type": "office" if on_site else "other",
        "to_office": on_site,
        "date_needed": start,
        "total_cost_cents": sum(variant.unit_cost_cents * qty for variant, qty in lines),
        "fulfilment": FULFIL_ON_SITE if on_site else FULFIL_SHIP,
        "ship_by": ship_by,
        "cancel_cutoff": None,
    }
    if order is None:
        order = Order(
            kind=ORDER_KIND_KIT,
            employee_id=employee.id,
            placed_by_id=None,  # placed by the webhook, not by a signed-in person
            placed_by_role=ROLE_PEOPLE_TEAM,
            created_at=now,
            sender_name="People team",
            sender_email=settings.people_team_email,
            sender_team="People",
            sender_office=None,
            purpose="New starter kit",
            headcount=None,
            **fields,
        )
        session.add(order)
        session.flush()
        assign_ref(order)
    else:
        _cancel_open_tasks(session, order_id=order.id)
        order.lines.clear()
        session.flush()
        for name, value in fields.items():
            setattr(order, name, value)
    order.lines.extend(OrderLine(variant=variant, quantity=qty, unit_cost_cents=variant.unit_cost_cents) for variant, qty in lines)

    if on_site:
        title = f"Assemble onboarding kit on site, office {office.name}, by {start.isoformat()}"
        session.add(
            PeopleTask(
                kind=TASK_ASSEMBLE_ON_SITE,
                title=title,
                status=TASK_OPEN,
                office_id=office.id,
                employee_id=employee.id,
                order_id=order.id,
                onboarding_todo_id=todo.id,
                due_date=start,
                created_at=now,
            )
        )
        outbox.enqueue(
            session,
            channel=CHANNEL_PEOPLE_TEAM,
            kind="kit_assembly",
            recipient="people-team-queue",
            subject=f"Assemble onboarding kit on site: {office.name}, by {start.isoformat()}",
            body=(
                f"{order.ref}: {employee.name} starts {start.isoformat()} in {office.name}. "
                "The office holds the kit, so it can be assembled on site. Approve the draft kit to charge it."
            ),
            dedupe_key=f"kit-assembly:{order.ref}:{start.isoformat()}",
            order_id=order.id,
        )
    else:
        title = (
            f"Ship kit by {ship_by.isoformat()}"
            if ship_by is not None
            else f"Ship kit: no restock lead time from the warehouse for {', '.join(unknown)}"
        )
        session.add(
            PeopleTask(
                kind=TASK_SHIP_KIT,
                title=title,
                status=TASK_OPEN,
                office_id=office.id,
                employee_id=employee.id,
                order_id=order.id,
                onboarding_todo_id=todo.id,
                due_date=ship_by,
                created_at=now,
            )
        )
    session.flush()
    return order


def _kit_summary(order: Order) -> dict[str, Any]:
    return {
        "status": order.status,
        "order_ref": order.ref,
        "fulfilment": order.fulfilment,
        "ship_by": order.ship_by.isoformat() if order.ship_by else None,
    }


# ---- the webhook --------------------------------------------------------------------------


def _check_event(session: Session, body: OnboardingEventIn) -> Office:
    office = find_office(session, body.office)
    if office is None:
        raise ApiError(422, {"message": f"Unknown office: {body.office}"})
    if body.consent:
        for label, value in (("t_shirt", body.sizes.t_shirt), ("hoodie", body.sizes.hoodie)):
            if not value or value.strip().upper() not in APPAREL_SIZES:
                raise ApiError(422, {"message": f"With consent, sizes.{label} must be one of {', '.join(APPAREL_SIZES)}."})
    return office


def _apply_onboarding(
    session: Session,
    body: OnboardingEventIn,
    office: Office,
    now: datetime,
    settings: Settings,
    warehouse: WarehouseClient,
) -> dict[str, Any]:
    today = now.date()
    employee = session.scalar(select(Employee).where(Employee.employee_id == body.employee_id))
    if employee is None:
        employee = Employee(
            employee_id=body.employee_id,
            name=body.name,
            office_id=office.id,
            team="",
            job_role="",
            updated_on=today,
            last_source="onboarding",
        )
        session.add(employee)
    employee.name = body.name
    employee.email = body.email.strip().lower()
    employee.office_id = office.id
    employee.start_date = body.start_date
    employee.updated_on = today
    employee.last_source = "onboarding"
    session.flush()

    todo = session.scalar(select(OnboardingTodo).where(OnboardingTodo.employee_id == employee.id))
    if todo is None:
        todo = OnboardingTodo(
            employee_id=employee.id,
            office_id=office.id,
            start_date=body.start_date,
            consent=body.consent,
            status=TODO_OPEN,
            created_at=now,
            updated_at=now,
        )
        session.add(todo)
    todo.office_id = office.id
    todo.start_date = body.start_date
    todo.consent = body.consent
    todo.updated_at = now
    session.flush()

    if not body.consent:
        withdraw_consent(session, employee, now=now)
        return {"result": "onboarding_recorded", "employee_id": body.employee_id, "consent": False, "kit": {"status": NOT_DRAFTED}}

    employee.consent = True
    employee.t_shirt_size = body.sizes.t_shirt.strip().upper()
    employee.hoodie_size = body.sizes.hoodie.strip().upper()
    session.flush()

    active = _active_kit(session, employee)
    if active is None or active.status == ORDER_DRAFT_PENDING:
        order = _draft_kit(
            session, employee=employee, todo=todo, office=office, order=active, now=now, settings=settings, warehouse=warehouse
        )
        kit = _kit_summary(order)
    else:
        kit = {**_kit_summary(active), "note": "already approved; not changed by this event"}
    return {"result": "onboarding_recorded", "employee_id": body.employee_id, "consent": True, "kit": kit}


def handle_onboarding_event(
    session: Session,
    body: OnboardingEventIn,
    *,
    now: datetime | None,
    settings: Settings,
    warehouse: WarehouseClient,
) -> dict[str, Any]:
    """Record one onboarding event once per event ID. Bad input is refused before anything is claimed."""
    now = now or utcnow()
    office = _check_event(session, body)
    return process_once(
        session,
        event_id=body.event_id,
        event_type="onboarding",
        now=now,
        apply=lambda: _apply_onboarding(session, body, office, now, settings, warehouse),
    )


# ---- the People team's decisions ----------------------------------------------------------


def _require_kit(order: Order) -> None:
    if order.kind != ORDER_KIND_KIT:
        raise ApiError(409, {"message": "This order is not a starter kit."})


def approve_kit(
    session: Session,
    order: Order,
    *,
    approver: User,
    now: datetime,
    settings: Settings,
    warehouse: WarehouseClient,
) -> Order:
    """The People team approves a draft kit: stock is reserved, the ledger is charged, nothing is shipped yet.

    A ship kit's ship-by is worked out again at approval, from the warehouse API's lead times now. An item
    that is out of stock, or that the API has no lead time for, blocks approval and says why (owner's answers 2 and 5).
    """
    _require_kit(order)
    if order.status != ORDER_DRAFT_PENDING:
        raise ApiError(409, {"message": f"This kit is {order.status}. Only a draft can be approved."})
    employee = order.employee
    office = employee.office
    for line in order.lines:
        if order.fulfilment == FULFIL_ON_SITE:
            if office_available(session, employee.office_id, line.variant.sku) < line.quantity:
                raise ApiError(409, {"message": f"{line.variant.sku} is out of stock at {office.name}, so this kit cannot be approved yet."})
        elif in_stock_message(line.variant, line.quantity):
            raise ApiError(
                409,
                {
                    "message": f"{line.variant.sku} ({line.variant.product.name} {line.variant.colour or ''} {line.variant.size or ''}".replace("  ", " ")
                    + ") is out of stock, so this kit cannot be approved yet."
                },
            )
    if order.fulfilment != FULFIL_ON_SITE:
        figures = restock_lead_times(warehouse, [(line.variant, line.quantity) for line in order.lines])
        unknown = sorted(sku for sku, days in figures.items() if days is None)
        if unknown:
            raise ApiError(409, {"message": f"No restock lead time from the warehouse for {', '.join(unknown)}, so this kit cannot be approved yet."})
        known = [days for days in figures.values() if days is not None]
        ship_by = kit_ship_by(order.date_needed, known, settings, _countries(settings, office))
        order.ship_by = ship_by
        for task in _open_tasks(session, order_id=order.id):
            if task.kind == TASK_SHIP_KIT:
                task.title = f"Ship kit by {ship_by.isoformat()}"
                task.due_date = ship_by
    for line in order.lines:
        if order.fulfilment == FULFIL_ON_SITE:
            reserve_office(session, employee.office_id, line.variant.sku, line.quantity)
        else:
            reserve(line.variant, line.quantity)
    order.status = ORDER_PLACED
    order.placed_at = now
    order.approved_by_id = approver.id
    order.approved_at = now
    ledger.write_charges(session, order, now=now)  # the existing ledger rules: one charge per line
    session.commit()
    return order


def decline_kit(session: Session, order: Order, *, note: str | None) -> Order:
    _require_kit(order)
    if order.status != ORDER_DRAFT_PENDING:
        raise ApiError(409, {"message": f"This kit is {order.status}. Only a draft can be declined."})
    order.status = ORDER_DECLINED
    order.rejection_reason = note or "Declined by the People team."
    _cancel_open_tasks(session, order_id=order.id)
    session.commit()
    return order


def check_off_task(session: Session, task: PeopleTask, *, user: User, now: datetime) -> PeopleTask:
    """Check off a People team task. A kit task also marks its onboarding to-do appropriately onboarded."""
    if task.status != TASK_OPEN:
        raise ApiError(409, {"message": f"This task is {task.status}."})
    if task.order_id is not None:
        order = session.get(Order, task.order_id)
        if order is not None and order.status == ORDER_DRAFT_PENDING:
            raise ApiError(409, {"message": "Approve the starter kit before checking off its task."})
    task.status = TASK_DONE
    task.done_at = now
    task.done_by_id = user.id
    if task.onboarding_todo_id is not None and task.kind in KIT_TASK_KINDS:
        todo = session.get(OnboardingTodo, task.onboarding_todo_id)
        if todo is not None:
            todo.status = TODO_DONE
            todo.updated_at = now
    session.commit()
    return task


def check_off_onboarding(session: Session, todo: OnboardingTodo, *, now: datetime) -> OnboardingTodo:
    """Check off the onboarding to-do itself (for an employee with no kit). Refused while kit work is open."""
    if todo.status == TODO_DONE:
        return todo
    if _open_tasks(session, onboarding_todo_id=todo.id):
        raise ApiError(409, {"message": "Check off the kit task first."})
    draft = session.scalar(
        select(Order).where(
            Order.employee_id == todo.employee_id, Order.kind == ORDER_KIND_KIT, Order.status == ORDER_DRAFT_PENDING
        )
    )
    if draft is not None:
        raise ApiError(409, {"message": "Approve or decline the starter kit first."})
    todo.status = TODO_DONE
    todo.updated_at = now
    session.commit()
    return todo
