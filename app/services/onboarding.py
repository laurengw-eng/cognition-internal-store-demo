"""Onboarding: the onboarding webhook, starter kits and the People team's tasks.

Owner's instruction (17 Dec 2026), recorded in DECISIONS.md under 'Added 17 Dec 2026 (onboarding)':
  - Every onboarding event stores the employee and an onboarding to-do.
  - Sizes are stored, and a starter kit is drafted, only when the employee consented.
  - The draft is not charged or shipped until the People team approves it.
  - Work back from the start date: ship-by = start date minus the ship window (services/shipping.py).
  - If the kit's office holds the whole kit, assemble it on site and ping the People team.
    Otherwise create a 'Ship kit by <date>' task.
  - Checking off the kit's task marks the onboarding to-do 'appropriately_onboarded'.

Owner's decisions (17 Dec 2026, first-principles.md section 24):
  - The kit goes to the starter's home office, from the sign-up, and holidays use that office's country.
    A sign-up with no home office drafts no kit: the People team queue is told, with a note.
  - The People team cannot decline a kit. It can override a draft (office, fulfilment or ship-by date) with
    a note, recorded on the order. A kit stays approvable after an override.

A kit is a standard Order with kind 'starter_kit'. It reserves nothing and writes no ledger entry
until it is approved; approval reserves stock and writes the charges.
"""

from __future__ import annotations

from datetime import date, datetime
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
    TASK_CONFIRM_HOME_OFFICE,
    TASK_DONE,
    TASK_OPEN,
    TASK_SHIP_KIT,
    TODO_DONE,
    TODO_OPEN,
)
from app.db import utcnow
from app.errors import ApiError
from app.models import Employee, Office, OnboardingTodo, Order, OrderLine, PeopleTask, Product, User, Variant
from app.schemas import KitOverrideIn, OnboardingEventIn
from app.services import ledger, outbox
from app.services.business_days import countries_for
from app.services.orders import assign_ref
from app.services.shipping import kit_ship_by, kit_ship_window
from app.services.stock import in_stock_message, office_available, reserve, reserve_office
from app.services.warehouse import WarehouseClient
from app.services.webhooks import process_once

ACTIVE_KIT_STATUSES = (ORDER_DRAFT_PENDING, ORDER_PLACED, ORDER_SHIPPED)
NOT_DRAFTED = "not_drafted"
NO_HOME_OFFICE_NOTE = "The sign-up gave no home office, so no kit is drafted. The People team has been asked to confirm one."
OPEN_DRAFT_NO_HOME_OFFICE_NOTE = "The sign-up gave no home office. The open draft was left as it was; the People team has been asked to confirm."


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


def _cancel_open_tasks(session: Session, **filters: Any) -> None:
    for task in _open_tasks(session, **filters):
        task.status = TASK_CANCELLED


def _home_office(session: Session, body: OnboardingEventIn) -> Office | None:
    """The sign-up's home office, or None when the sign-up gave none. An unknown name is refused before this (_check_event)."""
    return find_office(session, body.home_office) if body.home_office else None


# ---- consent ------------------------------------------------------------------------------


def withdraw_consent(session: Session, employee: Employee, *, now: datetime) -> None:
    """Consent is off: the employee's sizes are removed, and an unapproved kit is declined by the system.

    A kit already approved is left as it is; the People team decides what to do with it (DECISIONS.md).
    The People team itself cannot decline a kit (it can override a draft). Writes without committing; the caller commits.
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
    _cancel_open_tasks(session, employee_id=employee.id, kind=TASK_CONFIRM_HOME_OFFICE)


# ---- kit plans ----------------------------------------------------------------------------


def _kit_recipient(employee: Employee, office: Office, on_site: bool, settings: Settings) -> dict[str, Any]:
    """Where the kit goes, and which office holds it. On site, the office is the recipient; shipped, the starter is."""
    return {
        "kit_office": office,
        "fulfilment": FULFIL_ON_SITE if on_site else FULFIL_SHIP,
        "to_office": on_site,
        "recipient_name": employee.name,
        "recipient_contact": employee.email or settings.people_team_email,
        "recipient_address": office.address if on_site else "To confirm with the new starter",
        "recipient_city": office.name if on_site else "To confirm",
        "recipient_location_type": "office" if on_site else "other",
        "recipient_country": office.country,
    }


def _ship_plan(
    session: Session,
    *,
    lines: list[tuple[Variant, int]],
    start: date,
    office: Office,
    settings: Settings,
    warehouse: WarehouseClient,
) -> tuple[date | None, dict[str, Any] | None, list[str]]:
    """Ship-by, its window breakdown, and the SKUs the warehouse has no restock figure for (which leaves both None)."""
    figures = restock_lead_times(warehouse, lines)
    unknown = sorted(sku for sku, days in figures.items() if days is None)
    if unknown:
        return None, None, unknown
    known = [days for days in figures.values() if days is not None]
    return kit_ship_by(start, known, settings, _countries(settings, office)), kit_ship_window(settings, known), []


def _kit_tasks(
    session: Session,
    *,
    order: Order,
    employee: Employee,
    todo_id: int | None,
    office: Office,
    on_site: bool,
    ship_by: date | None,
    unknown: list[str],
    start: date,
    now: datetime,
) -> None:
    """Replace the kit's open tasks with the ones its fulfilment needs. On site, a ping goes to the People team."""
    _cancel_open_tasks(session, order_id=order.id)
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
                onboarding_todo_id=todo_id,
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
            dedupe_key=f"kit-assembly:{order.ref}:{office.name}:{start.isoformat()}",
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
                onboarding_todo_id=todo_id,
                due_date=ship_by,
                created_at=now,
            )
        )


def _holds_whole_kit(session: Session, office: Office, lines: list[tuple[Variant, int]]) -> bool:
    """The branch rule (rule F): the office holds every line in stock, so the kit is assembled there."""
    return all(office_available(session, office.id, variant.sku) >= qty for variant, qty in lines)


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
    """Create (or rebuild, when the start date, home office or sizes changed) the draft kit and its tasks."""
    start = todo.start_date
    lines = kit_lines(session, employee)
    on_site = _holds_whole_kit(session, office, lines)
    if on_site:
        ship_by, window, unknown = None, None, []
    else:
        ship_by, window, unknown = _ship_plan(session, lines=lines, start=start, office=office, settings=settings, warehouse=warehouse)

    fields = {
        **_kit_recipient(employee, office, on_site, settings),
        "status": ORDER_DRAFT_PENDING,
        "date_needed": start,
        "total_cost_cents": sum(variant.unit_cost_cents * qty for variant, qty in lines),
        "ship_by": ship_by,
        "ship_window": window,
        "ship_by_overridden": False,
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
        order.lines.clear()
        session.flush()
        for name, value in fields.items():
            setattr(order, name, value)
    order.lines.extend(OrderLine(variant=variant, quantity=qty, unit_cost_cents=variant.unit_cost_cents) for variant, qty in lines)
    _kit_tasks(
        session,
        order=order,
        employee=employee,
        todo_id=todo.id,
        office=office,
        on_site=on_site,
        ship_by=ship_by,
        unknown=unknown,
        start=start,
        now=now,
    )
    session.flush()
    return order


def _kit_summary(order: Order) -> dict[str, Any]:
    return {
        "status": order.status,
        "order_ref": order.ref,
        "fulfilment": order.fulfilment,
        "ship_by": order.ship_by.isoformat() if order.ship_by else None,
        "ship_window": order.ship_window,
    }


def _overridden(order: Order) -> bool:
    return bool(order.override_log)


def _draft_would_change(session: Session, order: Order, *, employee: Employee, office: Office, start: date) -> bool:
    """True when the event would change what the draft holds: its office, start date or sizes."""
    if order.office_for_kit is None or order.office_for_kit.id != office.id or order.date_needed != start:
        return True
    wanted = sorted((variant.sku, qty) for variant, qty in kit_lines(session, employee))
    held = sorted((line.variant.sku, line.quantity) for line in order.lines)
    return wanted != held


def _flag_missing_home_office(session: Session, *, employee: Employee, todo: OnboardingTodo, event_id: str, now: datetime) -> None:
    """The sign-up gave no home office: one People team task (until one is confirmed) and one queue message per event."""
    if not _open_tasks(session, employee_id=employee.id, kind=TASK_CONFIRM_HOME_OFFICE):
        session.add(
            PeopleTask(
                kind=TASK_CONFIRM_HOME_OFFICE,
                title=f"Confirm home office for {employee.employee_id}: the sign-up gave none, so no starter kit is drafted",
                status=TASK_OPEN,
                office_id=todo.office_id,
                employee_id=employee.id,
                onboarding_todo_id=todo.id,
                due_date=todo.start_date,
                created_at=now,
            )
        )
    outbox.enqueue(
        session,
        channel=CHANNEL_PEOPLE_TEAM,
        kind="home_office_missing",
        recipient="people-team-queue",
        subject=f"Confirm home office for {employee.employee_id}",
        body=(
            f"Employee {employee.employee_id} starts {todo.start_date.isoformat()} and the sign-up gave no home office, "
            "so no starter kit is drafted. Confirm the home office, then send the onboarding event again with it."
        ),
        dedupe_key=f"home-office-missing:{employee.employee_id}:{event_id}",
    )


def _resolve_home_office_flags(session: Session, employee: Employee) -> None:
    _cancel_open_tasks(session, employee_id=employee.id, kind=TASK_CONFIRM_HOME_OFFICE)


def _note_override_reset(session: Session, order: Order, *, event_id: str) -> None:
    outbox.enqueue(
        session,
        channel=CHANNEL_PEOPLE_TEAM,
        kind="kit_override_reset",
        recipient="people-team-queue",
        subject=f"Starter kit {order.ref} rebuilt from a new onboarding event",
        body=(
            "The starter's start date, home office or sizes changed, so the draft kit was rebuilt from the event. "
            "The People team's override is kept on the order's record, but it no longer applies. Check the kit again."
        ),
        dedupe_key=f"kit-override-reset:{order.ref}:{event_id}",
        order_id=order.id,
    )


# ---- the webhook --------------------------------------------------------------------------


def _check_event(session: Session, body: OnboardingEventIn) -> Office:
    office = find_office(session, body.office)
    if office is None:
        raise ApiError(422, {"message": f"Unknown office: {body.office}"})
    if body.home_office is not None and find_office(session, body.home_office) is None:
        raise ApiError(422, {"message": f"Unknown home office: {body.home_office}"})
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
    if active is not None and active.status != ORDER_DRAFT_PENDING:
        kit = {**_kit_summary(active), "note": "already approved; not changed by this event"}
        return {"result": "onboarding_recorded", "employee_id": body.employee_id, "consent": True, "kit": kit}

    home = _home_office(session, body)
    if home is None:
        # Do not guess an office. No draft is made; an open draft is left as it was.
        _flag_missing_home_office(session, employee=employee, todo=todo, event_id=body.event_id, now=now)
        kit = (
            {"status": NOT_DRAFTED, "note": NO_HOME_OFFICE_NOTE}
            if active is None
            else {**_kit_summary(active), "note": OPEN_DRAFT_NO_HOME_OFFICE_NOTE}
        )
        return {"result": "onboarding_recorded", "employee_id": body.employee_id, "consent": True, "kit": kit}

    if active is not None and _overridden(active):
        if not _draft_would_change(session, active, employee=employee, office=home, start=body.start_date):
            kit = {**_kit_summary(active), "note": "overridden by the People team; this event changed nothing"}
            return {"result": "onboarding_recorded", "employee_id": body.employee_id, "consent": True, "kit": kit}
        # The event changes what the override was made for, so the draft is rebuilt from the event and the People team is told.
        _note_override_reset(session, active, event_id=body.event_id)

    order = _draft_kit(
        session, employee=employee, todo=todo, office=home, order=active, now=now, settings=settings, warehouse=warehouse
    )
    _resolve_home_office_flags(session, employee)
    return {"result": "onboarding_recorded", "employee_id": body.employee_id, "consent": True, "kit": _kit_summary(order)}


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

    A ship kit's ship-by is worked out again at approval, from the warehouse API's lead times now, unless the
    People team set it by hand (an override keeps it). An item that is out of stock, or that the API has no lead
    time for, blocks approval and says why (owner's answers 2 and 5).
    """
    _require_kit(order)
    if order.status != ORDER_DRAFT_PENDING:
        raise ApiError(409, {"message": f"This kit is {order.status}. Only a draft can be approved."})
    office = order.office_for_kit
    for line in order.lines:
        if order.fulfilment == FULFIL_ON_SITE:
            if office_available(session, office.id, line.variant.sku) < line.quantity:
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
        if not order.ship_by_overridden:
            order.ship_by = kit_ship_by(order.date_needed, known, settings, _countries(settings, office))
        order.ship_window = kit_ship_window(settings, known)
        for task in _open_tasks(session, order_id=order.id):
            if task.kind == TASK_SHIP_KIT:
                task.title = f"Ship kit by {order.ship_by.isoformat()}"
                task.due_date = order.ship_by
    for line in order.lines:
        if order.fulfilment == FULFIL_ON_SITE:
            reserve_office(session, office.id, line.variant.sku, line.quantity)
        else:
            reserve(line.variant, line.quantity)
    order.status = ORDER_PLACED
    order.placed_at = now
    order.approved_by_id = approver.id
    order.approved_at = now
    ledger.write_charges(session, order, now=now)  # the existing ledger rules: one charge per line
    session.commit()
    return order


def override_kit(
    session: Session,
    order: Order,
    *,
    user: User,
    body: KitOverrideIn,
    now: datetime,
    settings: Settings,
    warehouse: WarehouseClient,
) -> Order:
    """The People team overrides a draft kit's office, fulfilment or ship-by date. The note and the change are recorded
    on the order. The kit stays a draft, so it is still approved (or not) by the normal rules.

    Only a draft can be overridden: an approved kit already holds stock and charges.
    """
    _require_kit(order)
    if order.status != ORDER_DRAFT_PENDING:
        raise ApiError(409, {"message": f"This kit is {order.status}. Only a draft can be overridden."})
    if body.office is None and body.fulfilment is None and body.ship_by is None:
        raise ApiError(422, {"message": "Say what to change: the office, the fulfilment or the ship-by date."})

    lines = [(line.variant, line.quantity) for line in order.lines]
    old_office = order.office_for_kit
    new_office = old_office
    if body.office is not None:
        new_office = find_office(session, body.office)
        if new_office is None:
            raise ApiError(422, {"message": f"Unknown office: {body.office}"})
    old_fulfilment = order.fulfilment
    if body.fulfilment is not None:
        new_fulfilment = body.fulfilment
    elif body.office is not None:
        # A new office with no fulfilment named: the branch rule decides for that office.
        new_fulfilment = FULFIL_ON_SITE if _holds_whole_kit(session, new_office, lines) else FULFIL_SHIP
    else:
        new_fulfilment = old_fulfilment
    on_site = new_fulfilment == FULFIL_ON_SITE
    if on_site and body.ship_by is not None:
        raise ApiError(422, {"message": "An on-site kit has no ship-by date. Change the fulfilment to ship to set one."})

    if on_site:
        ship_by, manual, window, unknown = None, False, None, []
    else:
        computed, window, unknown = _ship_plan(
            session, lines=lines, start=order.date_needed, office=new_office, settings=settings, warehouse=warehouse
        )
        if body.ship_by is not None:
            ship_by, manual = body.ship_by, True
        elif order.ship_by_overridden and old_fulfilment == FULFIL_SHIP:
            ship_by, manual = order.ship_by, True  # a date set by hand stays until the People team changes it
        else:
            ship_by, manual = computed, False

    changes: list[dict[str, Any]] = []
    if new_office.id != old_office.id:
        changes.append({"field": "office", "from": old_office.name, "to": new_office.name})
    if new_fulfilment != old_fulfilment:
        changes.append({"field": "fulfilment", "from": old_fulfilment, "to": new_fulfilment})
    old_ship_by = order.ship_by.isoformat() if order.ship_by else None
    new_ship_by = ship_by.isoformat() if ship_by else None
    if new_ship_by != old_ship_by:
        changes.append({"field": "ship_by", "from": old_ship_by, "to": new_ship_by})
    if not changes:
        raise ApiError(422, {"message": "Nothing changes: the kit already has that office, fulfilment and ship-by date."})

    order.override_log = [
        *(order.override_log or []),
        {"note": body.note, "by": user.name, "by_id": user.id, "at": now.isoformat(), "changes": changes},
    ]
    todo = session.scalar(select(OnboardingTodo).where(OnboardingTodo.employee_id == order.employee_id))
    _apply_kit_plan(
        session,
        order=order,
        employee=order.employee,
        todo_id=todo.id if todo else None,
        office=new_office,
        on_site=on_site,
        ship_by=ship_by,
        manual=manual,
        window=window,
        unknown=unknown,
        now=now,
        settings=settings,
    )
    session.commit()
    return order


def _apply_kit_plan(
    session: Session,
    *,
    order: Order,
    employee: Employee,
    todo_id: int | None,
    office: Office,
    on_site: bool,
    ship_by: date | None,
    manual: bool,
    window: dict[str, Any] | None,
    unknown: list[str],
    now: datetime,
    settings: Settings,
) -> None:
    """Write a draft kit's office, fulfilment, recipient, ship-by and tasks. Used by an override."""
    for name, value in {
        **_kit_recipient(employee, office, on_site, settings),
        "ship_by": ship_by,
        "ship_by_overridden": manual,
        "ship_window": window,
        "cancel_cutoff": None,
    }.items():
        setattr(order, name, value)
    session.flush()
    _kit_tasks(
        session,
        order=order,
        employee=employee,
        todo_id=todo_id,
        office=office,
        on_site=on_site,
        ship_by=ship_by,
        unknown=unknown,
        start=order.date_needed,
        now=now,
    )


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
        raise ApiError(409, {"message": "Approve the starter kit first."})
    todo.status = TODO_DONE
    todo.updated_at = now
    session.commit()
    return todo
