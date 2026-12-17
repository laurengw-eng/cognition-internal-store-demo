"""Request dependencies: database session, settings, the signed-in user and role checks.

STUB AUTH: the user is taken from the X-User-Email header and looked up in the users
table. That is for the demo only. Real sign-in (SSO) is out of scope. Roles always come
from the users table, never from a request header.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import ApiError
from app.models import User


def get_session(request: Request) -> Iterator[Session]:
    session: Session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_warehouse(request: Request):  # noqa: ANN201 - returns the WarehouseClient on app.state
    return request.app.state.warehouse


def current_user(request: Request, session: Session = Depends(get_session)) -> User:
    email = (request.headers.get("X-User-Email") or "").strip().lower()
    if not email:
        raise ApiError(401, {"message": "Send the X-User-Email header (demo sign-in; see README)."})
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        raise ApiError(401, {"message": "Unknown user."})
    return user


def require_roles(*roles: str) -> Callable[..., User]:
    def checker(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, {"message": f"This needs the role: {' or '.join(roles)}."})
        return user

    return checker
