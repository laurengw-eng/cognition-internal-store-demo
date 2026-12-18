"""Sample data for the demo (owner's decisions, 18 Dec 2026).

- 7A: a flag's follow-up goes to the manager of the ordering team. The People team is not a follow-up recipient
  in the sample data, because no sample order is placed by the People team and then flagged.
- 4A: the sample products carry no placeholder copy; the product page shows no description until one is supplied.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.constants import ROLE_MANAGER, ROLE_PEOPLE_TEAM
from app.db import utcnow
from app.models import Flag, OutboxMessage, Product, User
from seed import seed_all


def test_sample_flag_follow_up_goes_to_the_team_manager_not_the_people_team(app, settings):
    # Starting the app creates the tables; seed_all fills them the way seed.py does. Queries run while the app is up.
    with TestClient(app):
        with app.state.session_factory() as session:
            seed_all(session, settings, utcnow())
            managers = {u.email for u in session.scalars(select(User).where(User.role == ROLE_MANAGER))}
            people = {u.email for u in session.scalars(select(User).where(User.role == ROLE_PEOPLE_TEAM))}
            assert session.scalars(select(Flag)).all(), "the sample data should include a flagged order"
            follow_ups = session.scalars(select(OutboxMessage).where(OutboxMessage.kind == "flag_follow_up")).all()
            assert follow_ups, "the sample flag should send its follow-up to the team's manager"
            recipients = {m.recipient for m in follow_ups}
            assert recipients <= managers, f"follow-ups must go to a manager, got {recipients}"
            assert not recipients & people, "the People team is not a follow-up recipient in the sample data"


def test_sample_products_have_no_placeholder_copy(app, settings):
    with TestClient(app):
        with app.state.session_factory() as session:
            seed_all(session, settings, utcnow())
            descriptions = [p.description for p in session.scalars(select(Product)).all()]
    assert descriptions and all(d == "" for d in descriptions), "no 'Sample description' text in the demo"
