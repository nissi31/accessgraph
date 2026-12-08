"""Pydantic request/response schemas for the API layer."""
from __future__ import annotations

from pydantic import BaseModel


class UserCreate(BaseModel):
    username: str
    email: str


class GroupCreate(BaseModel):
    name: str
    description: str = ""


class ResourceCreate(BaseModel):
    name: str
    sensitivity: str = "low"  # "low" | "high"


class PolicyCreate(BaseModel):
    subject_type: str  # "USER" | "GROUP"
    subject_id: int
    resource_id: int
    action: str
    effect: str  # "ALLOW" | "DENY"


class DeviceCreate(BaseModel):
    name: str
    os: str
    user_id: int


class DeviceTransition(BaseModel):
    event: str


class AccessCheckRequest(BaseModel):
    user_id: int
    resource_id: int
    action: str
    device_id: int | None = None
