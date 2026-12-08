"""Append-only, hash-chained audit log.

Every entry stores the SHA-256 hash of the previous entry along with
its own hash. Recomputing the hashes front-to-back and comparing them
against what's stored detects any row that was edited or deleted after
the fact -- the same idea used by blockchains and git commit chains,
applied to something as mundane as an audit table. For a security
product's access-control layer, "can we prove the log wasn't altered"
is a real requirement, not decoration.

Storage backends
----------------
The chain logic (``_hash_entry`` + the verify loop) is shared; only
*where entries are stored* differs:

* ``SqlAuditStore``    -- the original SQLite/SQLAlchemy table. Default,
                          used for local development and the test suite.
* ``DynamoAuditStore`` -- an AWS DynamoDB table, used when deployed to
                          Lambda (where a local SQLite file would vanish
                          on every cold start).

Pick one with the ``AUDIT_BACKEND`` env var (``sqlite`` | ``dynamodb``).
The public functions ``append`` / ``list_entries`` / ``verify_chain``
keep their original signatures, so callers don't care which is active.
"""
from __future__ import annotations

import hashlib
import json
import os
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


@dataclass
class AuditEntry:
    """Backend-neutral view of one log entry. ``ts`` is the ISO-8601
    string that was hashed, so verification never depends on how a
    backend happens to store datetimes."""
    id: int
    ts: str
    actor: str
    action: str
    detail: str  # JSON string
    prev_hash: str
    hash: str

    def as_dict(self) -> dict:
        return {"id": self.id, "ts": self.ts, "actor": self.actor, "action": self.action,
                "detail": self.detail, "prev_hash": self.prev_hash, "hash": self.hash}


@dataclass
class VerificationResult:
    ok: bool
    broken_at: int | None = None


def _verify(entries: list[AuditEntry]) -> VerificationResult:
    """Walk the chain oldest-first. An entry is valid only if it points at
    the previous entry's hash AND its own hash recomputes correctly."""
    expected_prev = GENESIS_HASH
    for entry in entries:
        if entry.prev_hash != expected_prev:
            return VerificationResult(False, entry.id)
        recomputed = _hash_entry(entry.prev_hash, entry.actor, entry.action, entry.detail, entry.ts)
        if recomputed != entry.hash:
            return VerificationResult(False, entry.id)
        expected_prev = entry.hash
    return VerificationResult(True, None)


# --- SQLite backend (default / local fallback) ----------------------------


class SqlAuditStore:
    def append(self, session: Session, actor: str, action: str, detail_json: str) -> AuditEntry:
        last = session.query(AuditLog).order_by(AuditLog.id.desc()).first()
        prev_hash = last.hash if last else GENESIS_HASH

        ts = datetime.utcnow()
        entry_hash = _hash_entry(prev_hash, actor, action, detail_json, ts.isoformat())

        row = AuditLog(ts=ts, actor=actor, action=action, detail=detail_json,
                       prev_hash=prev_hash, hash=entry_hash)
        session.add(row)
        session.commit()
        session.refresh(row)
        return self._to_entry(row)

    def list_entries(self, session: Session) -> list[AuditEntry]:
        rows = session.query(AuditLog).order_by(AuditLog.id.asc()).all()
        return [self._to_entry(r) for r in rows]

    @staticmethod
    def _to_entry(row: AuditLog) -> AuditEntry:
        return AuditEntry(id=row.id, ts=row.ts.isoformat(), actor=row.actor, action=row.action,
                          detail=row.detail, prev_hash=row.prev_hash, hash=row.hash)


# --- DynamoDB backend -----------------------------------------------------


class DynamoAuditStore:
    """Table layout (see template.yaml):

        partition key  chain_id (S)  -- always "default": one ordered chain
        sort key       seq      (N)  -- 1, 2, 3, ... plays the role of the SQL id

    Keeping every entry in one partition means a single Query returns the
    chain already in order. That caps write throughput at one partition's
    limit (~1000 writes/s), which is far beyond what this project needs;
    a high-volume system would shard into several chains instead.
    """

    CHAIN_ID = "default"
    MAX_RETRIES = 5

    def __init__(self, table_name: str, region: str | None = None, endpoint_url: str | None = None):
        import boto3  # imported lazily so local dev doesn't need AWS libs configured

        self.table = boto3.resource("dynamodb", region_name=region, endpoint_url=endpoint_url).Table(table_name)

    def _last_item(self) -> dict | None:
        resp = self.table.query(
            KeyConditionExpression="chain_id = :c",
            ExpressionAttributeValues={":c": self.CHAIN_ID},
            ScanIndexForward=False,  # newest first
            Limit=1,
        )
        items = resp.get("Items", [])
        return items[0] if items else None

    def append(self, session: Session | None, actor: str, action: str, detail_json: str) -> AuditEntry:
        from botocore.exceptions import ClientError

        for _ in range(self.MAX_RETRIES):
            last = self._last_item()
            seq = int(last["seq"]) + 1 if last else 1
            prev_hash = last["hash"] if last else GENESIS_HASH
            ts = datetime.utcnow().isoformat()
            entry = AuditEntry(id=seq, ts=ts, actor=actor, action=action, detail=detail_json,
                               prev_hash=prev_hash, hash=_hash_entry(prev_hash, actor, action, detail_json, ts))
            item = {"chain_id": self.CHAIN_ID, "seq": seq, **{k: v for k, v in entry.as_dict().items() if k != "id"}}
            try:
                # Conditional put: fails if another writer already claimed
                # this seq. Then we re-read the tail and try again, so the
                # chain can never fork or have an entry overwritten.
                self.table.put_item(Item=item, ConditionExpression="attribute_not_exists(seq)")
                return entry
            except ClientError as exc:
                if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                    raise
        raise RuntimeError("audit append failed: too much concurrent write contention")

    def list_entries(self, session: Session | None) -> list[AuditEntry]:
        entries: list[AuditEntry] = []
        kwargs = {
            "KeyConditionExpression": "chain_id = :c",
            "ExpressionAttributeValues": {":c": self.CHAIN_ID},
            "ScanIndexForward": True,  # oldest first
        }
        while True:  # Query returns at most 1 MB per page; follow the pagination key
            resp = self.table.query(**kwargs)
            for it in resp.get("Items", []):
                entries.append(AuditEntry(id=int(it["seq"]), ts=it["ts"], actor=it["actor"], action=it["action"],
                                          detail=it["detail"], prev_hash=it["prev_hash"], hash=it["hash"]))
            if "LastEvaluatedKey" not in resp:
                return entries
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


# --- backend selection ----------------------------------------------------

_dynamo_store: DynamoAuditStore | None = None


def get_store() -> SqlAuditStore | DynamoAuditStore:
    """Read the env on every call (cheap) so tests can switch backends;
    the boto3 client itself is created once and reused across Lambda
    invocations."""
    global _dynamo_store
    if os.getenv("AUDIT_BACKEND", "sqlite").lower() == "dynamodb":
        table = os.environ["AUDIT_TABLE"]
        if _dynamo_store is None or _dynamo_store.table.name != table:
            _dynamo_store = DynamoAuditStore(table, endpoint_url=os.getenv("DYNAMODB_ENDPOINT") or None)
        return _dynamo_store
    return SqlAuditStore()


# --- public API (unchanged signatures) ------------------------------------


def append(session: Session, actor: str, action: str, detail: dict) -> AuditEntry:
    detail_json = json.dumps(detail, sort_keys=True, default=str)
    return get_store().append(session, actor, action, detail_json)


def list_entries(session: Session) -> list[AuditEntry]:
    return get_store().list_entries(session)


def verify_chain(session: Session) -> VerificationResult:
    return _verify(list_entries(session))
