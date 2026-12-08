"""Populate the database with a small, realistic org so the system can
be explored without wiring everything up by hand first.

Scenario: All-Employees is the root group. Engineering and Finance sit
under it. Alice is a backend engineer (Engineering). Bob is a
contractor who was added to Engineering for a project but should NOT
be able to reach the production database, so he gets an explicit
per-user DENY on top of the group-inherited ALLOW -- a real case for
the "explicit deny always wins" rule, not a contrived one. Carol is on
Finance. There's a low-sensitivity wiki (anyone in All-Employees can
read it) and a high-sensitivity prod-db (Engineering can read/write,
but only from a COMPLIANT device).
"""
from __future__ import annotations

from app import graph
from app.db import SessionLocal, reset_db
from app.models import Device, Effect, Group, Policy, Resource, SubjectType, User


def run() -> None:
    reset_db()
    graph.invalidate_cache()
    session = SessionLocal()

    all_employees = Group(name="All-Employees")
    engineering = Group(name="Engineering", parents=[all_employees])
    finance = Group(name="Finance", parents=[all_employees])
    session.add_all([all_employees, engineering, finance])
    session.commit()

    alice = User(username="alice", email="alice@example.com", groups=[engineering])
    bob = User(username="bob", email="bob@example.com", groups=[engineering])  # contractor
    carol = User(username="carol", email="carol@example.com", groups=[finance])
    session.add_all([alice, bob, carol])
    session.commit()

    wiki = Resource(name="wiki", sensitivity="low")
    prod_db = Resource(name="prod-db", sensitivity="high")
    session.add_all([wiki, prod_db])
    session.commit()

    policies = [
        Policy(subject_type=SubjectType.GROUP, subject_id=all_employees.id,
               resource_id=wiki.id, action="*", effect=Effect.ALLOW),
        Policy(subject_type=SubjectType.GROUP, subject_id=engineering.id,
               resource_id=prod_db.id, action="read", effect=Effect.ALLOW),
        Policy(subject_type=SubjectType.GROUP, subject_id=engineering.id,
               resource_id=prod_db.id, action="write", effect=Effect.ALLOW),
        # Bob inherits an ALLOW from Engineering above, but is explicitly
        # denied on prod-db -- exercising the "explicit deny always wins"
        # rule for real, not just in a unit test.
        Policy(subject_type=SubjectType.USER, subject_id=bob.id,
               resource_id=prod_db.id, action="*", effect=Effect.DENY),
    ]
    session.add_all(policies)
    session.commit()

    alice_laptop = Device(name="alice-macbook", os="macOS", user_id=alice.id)
    bob_laptop = Device(name="bob-thinkpad", os="Windows", user_id=bob.id)
    session.add_all([alice_laptop, bob_laptop])
    session.commit()

    session.close()


if __name__ == "__main__":
    run()
