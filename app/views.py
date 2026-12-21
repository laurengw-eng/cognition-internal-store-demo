"""Shapes what each signed-in user may see. The rules are checked here, in one place.

- Prices: none on the public catalogue. Unit cost and order totals: People team only.
- Stock: every role sees "N in stock" and, when out, the lead time and substitute.
- Conference gear: members see counts only (first-principles.md section 6).
"""

from __future__ import annotations

from typing import Any

from app.config import Settings
from app.constants import (
    GEAR_CONFERENCE,
    ROLE_MEMBER,
    ROLE_PEOPLE_TEAM,
    STOCK_OUT,
)
from app.constants import ORDER_KIND_KIT, ROLE_MANAGER
from app.models import Cart, Employee, Flag, OnboardingTodo, Order, PeopleTask, Product, ReconciliationItem, User, Variant
from app.services.orders import cart_ship_window, sender_defaults
from app.services.stock import in_stock_message, stock_state


def _is_people_team(user: User) -> bool:
    return user.role == ROLE_PEOPLE_TEAM


def variant_out(variant: Variant, user: User, settings: Settings) -> dict[str, Any]:
    state = stock_state(variant, settings.low_stock_threshold)
    out: dict[str, Any] = {
        "id": variant.id,
        "sku": variant.sku,
        "colour": variant.colour,
        "size": variant.size,
        "available": max(variant.available, 0),
        "status": state,
        "message": f"{max(variant.available, 0)} in stock",
    }
    if state == STOCK_OUT:
        out["lead_time_days"] = variant.lead_time_days
        out["substitute_sku"] = variant.substitute_sku
    if _is_people_team(user):
        out["unit_cost_cents"] = variant.unit_cost_cents
    return out


def product_summary(product: Product, user: User) -> dict[str, Any]:
    counts_only = product.gear_class == GEAR_CONFERENCE and user.role == ROLE_MEMBER
    available = sum(max(v.available, 0) for v in product.variants)
    out: dict[str, Any] = {
        "id": product.id,
        "slug": product.slug,
        "name": product.name,
        "gear_class": product.gear_class,
        "available_total": available,
        "in_stock": available > 0,
        "counts_only": counts_only,
    }
    if not counts_only:
        out.update(
            {
                "collections": product.collections,
                "category": product.category,
                "size_kind": product.size_kind,
                "image_url": product.image_url,
            }
        )
    return out


def product_detail(product: Product, user: User, settings: Settings) -> dict[str, Any]:
    out = product_summary(product, user)
    if out["counts_only"]:
        return out
    out["description"] = product.description
    out["variants"] = [variant_out(v, user, settings) for v in product.variants]
    return out


def cart_out(cart: Cart, settings: Settings) -> dict[str, Any]:
    lines = []
    for line in cart.lines:
        variant = line.variant
        lines.append(
            {
                "sku": variant.sku,
                "product": variant.product.name,
                "colour": variant.colour,
                "size": variant.size,
                "quantity": line.quantity,
                "available": max(variant.available, 0),
                "warning": in_stock_message(variant, line.quantity),
            }
        )
    return {
        "id": cart.id,
        "lines": lines,
        "item_count": sum(line["quantity"] for line in lines),
        "can_place": bool(lines) and all(line["warning"] is None for line in lines),
        "ship_window": cart_ship_window(cart, settings),
    }


def order_out(order: Order, user: User, settings: Settings) -> dict[str, Any]:
    show_cost = _is_people_team(user)
    lines = []
    for line in order.lines:
        item: dict[str, Any] = {
            "sku": line.variant.sku,
            "product": line.variant.product.name,
            "colour": line.variant.colour,
            "size": line.variant.size,
            "quantity": line.quantity,
        }
        if show_cost:
            item["unit_cost_cents"] = line.unit_cost_cents
        lines.append(item)
    out: dict[str, Any] = {
        "id": order.id,
        "ref": order.ref,
        "kind": order.kind,
        "status": order.status,
        "placed_at": order.placed_at.isoformat() if order.placed_at else None,
        "date_needed": order.date_needed.isoformat(),
        "ship_by": order.ship_by.isoformat() if order.ship_by else None,
        "cancel_cutoff": order.cancel_cutoff.isoformat() if order.cancel_cutoff else None,
        "cancel_free_minutes": settings.free_cancel_minutes,
        "ship_window": order.ship_window,
        "sender": {
            "name": order.sender_name,
            "email": order.sender_email,
            "team": order.sender_team,
            "office": order.sender_office,
        },
        "recipient": {
            "name": order.recipient_name,
            "address": order.recipient_address,
            "city": order.recipient_city,
            "location_type": order.recipient_location_type,
            "contact": order.recipient_contact,
        },
        "to_office": order.to_office,
        "purpose": order.purpose,
        "headcount": order.headcount,
        "tracking_number": order.tracking_number,
        "carrier": order.carrier,
        "shipped_at": order.shipped_at.isoformat() if order.shipped_at else None,
        "cancelled_at": order.cancelled_at.isoformat() if order.cancelled_at else None,
        "rejection_reason": order.rejection_reason,
        "purpose_question": order.purpose_question,
        "lines": lines,
    }
    if order.kind == ORDER_KIND_KIT:
        office = order.office_for_kit
        out["fulfilment"] = order.fulfilment
        out["kit_office"] = office.name if office else None
    if show_cost:
        out["total_cost_cents"] = order.total_cost_cents
        # The People team's overrides and their notes: the People team only.
        out["overrides"] = order.override_log or []
    if order.flag is not None:
        out["flag"] = {"id": order.flag.id, "status": order.flag.status}
    return out


def flag_out(flag: Flag, user: User) -> dict[str, Any]:
    context = dict(flag.context or {})
    if user.role == ROLE_MANAGER and isinstance(context.get("location"), dict):
        # Managers see the event context (city, location type, purpose, dates) but not the address.
        context["location"] = {k: v for k, v in context["location"].items() if k != "address"}
    out: dict[str, Any] = {
        "id": flag.id,
        "order_id": flag.order_id,
        "order_ref": flag.order.ref,
        "status": flag.status,
        "threshold": flag.threshold,
        "breaches": flag.breaches,
        "context": context,
        "created_at": flag.created_at.isoformat(),
    }
    return out


def admin_order_out(order: Order, user: User) -> dict[str, Any]:
    """One order, read only, for a flag's detail (Admin page for the People team, Team page for managers).

    Items and quantities as placed, the team, purpose, dates, headcount, the recipient's name, city and location type,
    status, tracking and the flag. The People team also gets the recipient's street address; a manager does not, and
    the key is left out rather than blanked. Names, contacts and costs are not on this view.
    """
    recipient: dict[str, Any] = {
        "name": order.recipient_name,
        "city": order.recipient_city,
        "location_type": order.recipient_location_type,
    }
    if _is_people_team(user):
        recipient["address"] = order.recipient_address
    flag = order.flag
    return {
        "id": order.id,
        "ref": order.ref,
        "status": order.status,
        "sender_team": order.sender_team,
        "purpose": order.purpose,
        "headcount": order.headcount,
        "date_needed": order.date_needed.isoformat(),
        "ship_by": order.ship_by.isoformat() if order.ship_by else None,
        "placed_at": order.placed_at.isoformat() if order.placed_at else None,
        "lines": [
            {
                "sku": line.variant.sku,
                "product": line.variant.product.name,
                "colour": line.variant.colour,
                "size": line.variant.size,
                "quantity": line.quantity,
            }
            for line in order.lines
        ],
        "recipient": recipient,
        "tracking_number": order.tracking_number,
        "carrier": order.carrier,
        "flag": None if flag is None else {"status": flag.status, "threshold": flag.threshold, "breaches": flag.breaches},
    }


def me_out(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "team": user.team,
        "office": user.office.name if user.office else None,
        "sender_defaults": sender_defaults(user),
    }


# ---- onboarding and sizes (DECISIONS.md, 'Added 17 Dec 2026 (onboarding)') ---------------


def employee_out(employee: Employee) -> dict[str, Any]:
    """Full row. People team only: names and sizes of individuals."""
    return {
        "employee_id": employee.employee_id,
        "name": employee.name,
        "email": employee.email,
        "office": employee.office.name,
        "team": employee.team,
        "job_role": employee.job_role,
        "start_date": employee.start_date.isoformat() if employee.start_date else None,
        "consent": employee.consent,
        "t_shirt_size": employee.t_shirt_size,
        "hoodie_size": employee.hoodie_size,
        "updated_on": employee.updated_on.isoformat(),
        "last_source": employee.last_source,
    }


def own_sizes_out(employee: Employee | None) -> dict[str, Any]:
    """A member's own sizes. Only ever the signed-in person's row."""
    if employee is None:
        return {"on_file": False, "consent": False, "t_shirt_size": None, "hoodie_size": None, "updated_on": None}
    return {
        "on_file": True,
        "consent": employee.consent,
        "t_shirt_size": employee.t_shirt_size,
        "hoodie_size": employee.hoodie_size,
        "updated_on": employee.updated_on.isoformat(),
    }


def onboarding_out(todo: OnboardingTodo, open_tasks: int) -> dict[str, Any]:
    employee = todo.employee
    kit = None
    kit_order = next(
        (o for o in sorted(employee.kit_orders, key=lambda o: o.id, reverse=True) if o.kind == ORDER_KIND_KIT),
        None,
    )
    if kit_order is not None:
        kit = {
            "order_ref": kit_order.ref,
            "status": kit_order.status,
            "fulfilment": kit_order.fulfilment,
            "ship_by": kit_order.ship_by.isoformat() if kit_order.ship_by else None,
            "ship_window": kit_order.ship_window,
        }
    return {
        "id": todo.id,
        "employee_id": employee.employee_id,
        "name": employee.name,
        "office": todo.office.name,
        "start_date": todo.start_date.isoformat(),
        "consent": todo.consent,
        "status": todo.status,
        "open_tasks": open_tasks,
        "kit": kit,
    }


def task_out(task: PeopleTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "kind": task.kind,
        "title": task.title,
        "status": task.status,
        "office": task.office.name if task.office else None,
        "employee_id": task.employee.employee_id if task.employee else None,
        "order_ref": task.order.ref if task.order else None,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "done_at": task.done_at.isoformat() if task.done_at else None,
    }


def reconciliation_out(item: ReconciliationItem) -> dict[str, Any]:
    """A warehouse update held for the People team (first-principles.md section 14). People team only."""
    return {
        "id": item.id,
        "kind": item.kind,
        "status": item.status,
        "summary": item.summary,
        "order_ref": item.order.ref if item.order else item.details.get("order_ref"),
        "event_id": item.event_id,
        "details": item.details,
        "created_at": item.created_at.isoformat(),
        "decided_at": item.decided_at.isoformat() if item.decided_at else None,
        "decision_note": item.decision_note,
    }
