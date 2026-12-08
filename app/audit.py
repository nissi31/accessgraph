"""Append-only, hash-chained audit log.

Every entry stores the SHA-256 hash of the previous entry along with
its own hash. Recomputing the hashes front-to-back and comparing them
against what's stored detects any row that was edited or deleted after
the fact -- the same idea used by blockchains and git commit chains,
applied to something as mundane as an audit table. For a security
product's access-control layer, "can we prove the log wasn't altered"
is a real requirement, not decoration.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import AuditLog

GENESIS_HASH = "0" * 64


def _hash_entry(prev_hash: str, actor: str, action: str, detail: str, ts: str) -> str:
    payload = json.dumps(
        {"prev_hash": prev_hash, "actor": actor, "action": action, "detail": detail, "ts": ts},
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def append(session: Session, actor: str, action: str, detail: dict) -> AuditLog:
    last = session.query(AuditLog).order_by(AuditLog.id.desc()).first()
    prev_hash = last.hash if last else GENESIS_HASH

    ts = datetime.utcnow()
    detail_json = json.dumps(detail, sort_keys=True, default=str)
    entry_hash = _hash_entry(prev_hash, actor, action, detail_json, ts.isoformat())

    entry = AuditLog(
        ts=ts,
        actor=actor,
        action=action,
        detail=detail_json,
        prev_hash=prev_hash,
        hash=entry_hash,
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return entry


@dataclass
class VerificationResult:
    ok: bool
    broken_at: int | None = None


def verify_chain(session: Session) -> VerificationResult:
    entries = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
    expected_prev = GENESIS_HASH
    for entry in entries:
        if entry.prev_hash != expected_prev:
            return VerificationResult(False, entry.id)
        recomputed = _hash_entry(
            entry.prev_hash, entry.actor, entry.action, entry.detail, entry.ts.isoformat()
        )
        if recomputed != entry.hash:
            return VerificationResult(False, entry.id)
        expected_prev = entry.hash
    return VerificationResult(True, None)
