"""End-to-end demo: seed the database, then run a handful of access
checks that exercise every interesting code path -- nested-group
inheritance, an explicit deny overriding an inherited allow, and the
device-compliance gate, each shown on its own rather than one masking
another. No server needed.

Run with: python -m scripts.demo
"""
from __future__ import annotations

import json

from app import audit, seed
from app.db import SessionLocal
from app.device_fsm import DeviceEvent, next_state
from app.models import AuditLog, Device, Resource, User
from app.policy import evaluate


def _print_decision(label: str, decision) -> None:
    print(f"\n--- {label} ---")
    print(json.dumps(decision.as_dict(), indent=2))


def _enroll_and_pass(session, device) -> None:
    for event in (DeviceEvent.ENROLL, DeviceEvent.APPROVE, DeviceEvent.COMPLIANCE_PASS):
        device.state = next_state(device.state, event)
    session.commit()


def main() -> None:
    seed.run()
    session = SessionLocal()

    alice = session.query(User).filter_by(username="alice").first()
    bob = session.query(User).filter_by(username="bob").first()
    wiki = session.query(Resource).filter_by(name="wiki").first()
    prod_db = session.query(Resource).filter_by(name="prod-db").first()
    alice_device = session.query(Device).filter_by(name="alice-macbook").first()
    bob_device = session.query(Device).filter_by(name="bob-thinkpad").first()

    _print_decision(
        "1. Alice reads the wiki (ALLOW inherited from All-Employees, two hops up)",
        evaluate(session, alice.id, wiki.id, "read"),
    )

    # Get Bob's device to COMPLIANT first, so what blocks him next is
    # unambiguously the policy engine, not the device gate.
    _enroll_and_pass(session, bob_device)
    _print_decision(
        "2. Bob tries prod-db from a COMPLIANT device (Engineering allows it, "
        "but Bob has an explicit per-user DENY -- deny wins over the inherited allow)",
        evaluate(session, bob.id, prod_db.id, "read", device_id=bob_device.id),
    )

    _print_decision(
        "3. Alice tries prod-db with no device specified (high-sensitivity gate blocks it)",
        evaluate(session, alice.id, prod_db.id, "read"),
    )
    _print_decision(
        "4. Alice tries prod-db from her laptop, which isn't compliant yet",
        evaluate(session, alice.id, prod_db.id, "read", device_id=alice_device.id),
    )

    _enroll_and_pass(session, alice_device)
    _print_decision(
        "5. Alice tries prod-db again now that her laptop is COMPLIANT -> allowed",
        evaluate(session, alice.id, prod_db.id, "read", device_id=alice_device.id),
    )

    result = audit.verify_chain(session)
    count = session.query(AuditLog).count()
    print(f"\nAudit log verified: {result.ok} ({count} entries, tamper-evident hash chain)")
    session.close()


if __name__ == "__main__":
    main()
