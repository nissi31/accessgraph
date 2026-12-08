"""AccessGraph API.

A small REST surface over the identity/access model: create users,
groups, resources, devices and policies; wire up group hierarchy and
membership; drive device state transitions; and run access checks.
Every mutating call and every access check ends up in the
tamper-evident audit log (see app/audit.py).
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app import audit, graph
from app.db import SessionLocal, init_db
from app.device_fsm import DeviceEvent, InvalidTransition, next_state
from app.models import Device, Effect, Group, Policy, Resource, SubjectType, User
from app.policy import evaluate
from app.schemas import (
    AccessCheckRequest,
    DeviceCreate,
    DeviceTransition,
    GroupCreate,
    PolicyCreate,
    ResourceCreate,
    UserCreate,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    # On Lambda the SQLite file lives in /tmp and starts empty on every
    # cold start, so a deployed demo can opt in to loading the sample org.
    if os.getenv("SEED_ON_STARTUP") == "1":
        from app import seed
        seed.run()
    yield


app = FastAPI(title="AccessGraph", version="0.2.0", lifespan=lifespan)

# CORS: the React dev server (Vite, port 5173) runs on a different origin
# from the API, so browsers block its requests unless we allow it here.
# CORS_ORIGINS is a comma-separated list; set it to your deployed
# frontend's URL in production.
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


# --- read-only list endpoints (used by the frontend) --------------------


@app.get("/users")
def list_users(session: Session = Depends(get_session)):
    """All users, with the IDs of the groups they belong to *directly*
    (inherited groups are computed per access check, not stored)."""
    users = session.query(User).order_by(User.id.asc()).all()
    return [
        {"id": u.id, "username": u.username, "email": u.email, "group_ids": [g.id for g in u.groups]}
        for u in users
    ]


@app.get("/groups")
def list_groups(session: Session = Depends(get_session)):
    """All groups, with their direct parent group IDs (the hierarchy edges)."""
    groups = session.query(Group).order_by(Group.id.asc()).all()
    return [
        {"id": g.id, "name": g.name, "description": g.description, "parent_ids": [p.id for p in g.parents]}
        for g in groups
    ]


@app.get("/resources")
def list_resources(session: Session = Depends(get_session)):
    resources = session.query(Resource).order_by(Resource.id.asc()).all()
    return [{"id": r.id, "name": r.name, "sensitivity": r.sensitivity} for r in resources]


# --- create endpoints ----------------------------------------------------


@app.post("/users")
def create_user(payload: UserCreate, session: Session = Depends(get_session)):
    user = User(username=payload.username, email=payload.email)
    session.add(user)
    session.commit()
    session.refresh(user)
    audit.append(session, actor="api", action="create_user", detail={"user_id": user.id})
    return {"id": user.id, "username": user.username}


@app.post("/groups")
def create_group(payload: GroupCreate, session: Session = Depends(get_session)):
    group = Group(name=payload.name, description=payload.description)
    session.add(group)
    session.commit()
    session.refresh(group)
    audit.append(session, actor="api", action="create_group", detail={"group_id": group.id})
    return {"id": group.id, "name": group.name}


@app.post("/resources")
def create_resource(payload: ResourceCreate, session: Session = Depends(get_session)):
    resource = Resource(name=payload.name, sensitivity=payload.sensitivity)
    session.add(resource)
    session.commit()
    session.refresh(resource)
    audit.append(session, actor="api", action="create_resource", detail={"resource_id": resource.id})
    return {"id": resource.id, "name": resource.name}


@app.post("/devices")
def create_device(payload: DeviceCreate, session: Session = Depends(get_session)):
    if session.get(User, payload.user_id) is None:
        raise HTTPException(404, "user not found")
    device = Device(name=payload.name, os=payload.os, user_id=payload.user_id)
    session.add(device)
    session.commit()
    session.refresh(device)
    audit.append(session, actor="api", action="create_device", detail={"device_id": device.id})
    return {"id": device.id, "state": device.state.value}


@app.post("/policies")
def create_policy(payload: PolicyCreate, session: Session = Depends(get_session)):
    try:
        subject_type = SubjectType(payload.subject_type)
        effect = Effect(payload.effect)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    policy = Policy(
        subject_type=subject_type,
        subject_id=payload.subject_id,
        resource_id=payload.resource_id,
        action=payload.action,
        effect=effect,
    )
    session.add(policy)
    session.commit()
    session.refresh(policy)
    audit.append(session, actor="api", action="create_policy", detail={"policy_id": policy.id})
    return {"id": policy.id}


@app.post("/users/{user_id}/groups/{group_id}")
def add_membership(user_id: int, group_id: int, session: Session = Depends(get_session)):
    user = session.get(User, user_id)
    group = session.get(Group, group_id)
    if not user or not group:
        raise HTTPException(404, "user or group not found")
    user.groups.append(group)
    session.commit()
    graph.invalidate_cache()
    audit.append(session, actor="api", action="add_membership", detail={"user_id": user_id, "group_id": group_id})
    return {"ok": True}


@app.post("/groups/{group_id}/parent/{parent_id}")
def add_parent(group_id: int, parent_id: int, session: Session = Depends(get_session)):
    group = session.get(Group, group_id)
    parent = session.get(Group, parent_id)
    if not group or not parent:
        raise HTTPException(404, "group not found")
    group.parents.append(parent)
    session.commit()
    graph.invalidate_cache()
    audit.append(session, actor="api", action="add_parent", detail={"group_id": group_id, "parent_id": parent_id})
    return {"ok": True}


@app.post("/devices/{device_id}/transition")
def transition_device(device_id: int, payload: DeviceTransition, session: Session = Depends(get_session)):
    device = session.get(Device, device_id)
    if not device:
        raise HTTPException(404, "device not found")
    try:
        event = DeviceEvent(payload.event)
        new_state = next_state(device.state, event)
    except (ValueError, InvalidTransition) as exc:
        raise HTTPException(400, str(exc)) from exc

    old_state = device.state
    device.state = new_state
    session.commit()
    audit.append(
        session,
        actor="api",
        action="device_transition",
        detail={"device_id": device_id, "from": old_state.value, "to": new_state.value, "event": event.value},
    )
    return {"id": device.id, "state": device.state.value}


@app.post("/access-check")
def access_check(payload: AccessCheckRequest, session: Session = Depends(get_session)):
    decision = evaluate(session, payload.user_id, payload.resource_id, payload.action, payload.device_id)
    return decision.as_dict()


@app.get("/audit-log")
def get_audit_log(session: Session = Depends(get_session)):
    # Goes through the audit module so it works with either backend
    # (SQLite locally, DynamoDB on Lambda). The hashes are included so
    # the UI can show the chain links.
    return [e.as_dict() for e in audit.list_entries(session)]


@app.get("/audit-log/verify")
def verify_audit_log(session: Session = Depends(get_session)):
    result = audit.verify_chain(session)
    return {"ok": result.ok, "broken_at": result.broken_at}
