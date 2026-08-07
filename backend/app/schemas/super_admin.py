"""Schemas for super-admin endpoints: cross-residence management, password
resets, and service toggling."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ResidenceListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    is_active: bool
    logo_url: str | None
    admin_count: int = 0
    room_count: int = 0
    checkin_count_24h: int = 0
    created_at: datetime


class ResidenceListOut(BaseModel):
    residences: list[ResidenceListItem]
    total: int


class ToggleServicePayload(BaseModel):
    is_active: bool


class ToggleServiceResult(BaseModel):
    residence_id: UUID
    residence_name: str
    is_active: bool


class CreateResidencePayload(BaseModel):
    residence_name: str
    admin_email: str
    admin_full_name: str


class CreateResidenceResult(BaseModel):
    residence_id: UUID
    residence_name: str
    admin_user_id: UUID
    admin_email: str
    # Vrai si l'email d'invitation brandé est parti ; faux sinon (note =
    # raison : config Resend manquante/incorrecte, ou compte déjà actif).
    email_sent: bool
    email_note: str | None = None


class ResetPasswordResult(BaseModel):
    user_id: UUID
    email: str
    email_sent: bool
