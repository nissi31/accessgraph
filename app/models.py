"""ORM models for AccessGraph.

The schema is intentionally small: users, groups (with a nested
parent/child hierarchy), devices, resources and policies, plus an
append-only audit log. Nested groups and multi-subject policies are
the two things that make permission evaluation non-trivial -- see
app/graph.py and app/policy.py for how that's resolved.
"""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, String, Table
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class DeviceState(str, enum.Enum):
    UNENROLLED = "UNENROLLED"
    PENDING = "PENDING"
    ENROLLED = "ENROLLED"
    COMPLIANT = "COMPLIANT"
    NON_COMPLIANT = "NON_COMPLIANT"
    QUARANTINED = "QUARANTINED"


class Effect(str, enum.Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"


class SubjectType(str, enum.Enum):
    USER = "USER"
    GROUP = "GROUP"


# --- association tables -----------------------------------------------

group_memberships = Table(
    "group_memberships",
    Base.metadata,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("group_id", ForeignKey("groups.id"), primary_key=True),
)

group_parents = Table(
    "group_parents",
    Base.metadata,
    Column("group_id", ForeignKey("groups.id"), primary_key=True),
    Column("parent_id", ForeignKey("groups.id"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    groups: Mapped[list["Group"]] = relationship(
        secondary=group_memberships, back_populates="members"
    )
    devices: Mapped[list["Device"]] = relationship(back_populates="owner")


class Group(Base):
    __tablename__ = "groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    description: Mapped[str] = mapped_column(String(256), default="")

    members: Mapped[list["User"]] = relationship(
        secondary=group_memberships, back_populates="groups"
    )
    # Groups this group directly inherits from (its parents in the
    # hierarchy). Self-referential many-to-many, so the join columns
    # are spelled out as strings for SQLAlchemy to resolve lazily.
    parents: Mapped[list["Group"]] = relationship(
        "Group",
        secondary=group_parents,
        primaryjoin="Group.id==group_parents.c.group_id",
        secondaryjoin="Group.id==group_parents.c.parent_id",
        backref="children",
    )


class Resource(Base):
    __tablename__ = "resources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    # "low" resources ignore device posture; "high" resources require
    # the requesting device to be COMPLIANT (see app/policy.py).
    sensitivity: Mapped[str] = mapped_column(String(16), default="low")


class Policy(Base):
    __tablename__ = "policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_type: Mapped[SubjectType] = mapped_column(Enum(SubjectType))
    subject_id: Mapped[int] = mapped_column(Integer)  # a user_id or group_id
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id"))
    action: Mapped[str] = mapped_column(String(32))  # e.g. "read", "write", "*"
    effect: Mapped[Effect] = mapped_column(Enum(Effect))

    resource: Mapped["Resource"] = relationship()


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    os: Mapped[str] = mapped_column(String(32), default="unknown")
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    state: Mapped[DeviceState] = mapped_column(
        Enum(DeviceState), default=DeviceState.UNENROLLED
    )

    owner: Mapped["User"] = relationship(back_populates="devices")


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str] = mapped_column(String(4096))  # JSON string
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
