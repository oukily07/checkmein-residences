import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.checkin import CheckInStatus
from app.schemas.guest import GuestOut


class RoomCreate(BaseModel):
    room_number: str
    floor: str | None = None

    # Infos fixes par appartement (configurées une seule fois)
    address: str | None = None
    google_maps_url: str | None = None
    parking_info: str | None = None
    wifi_name: str | None = None
    wifi_password: str | None = None
    house_rules: str | None = None
    arrival_instructions: str | None = None
    residence_guide: str | None = None
    checkin_time: str | None = None
    checkout_time: str | None = None
    useful_contacts: str | None = None
    building_name: str | None = None
    requires_identity_scan: bool = True
    requires_signature: bool = True
    access_code_reveal_mode: str = "after_identity"


class RoomUpdate(BaseModel):
    """Mise à jour partielle des infos d'un appartement."""
    address: str | None = None
    google_maps_url: str | None = None
    parking_info: str | None = None
    wifi_name: str | None = None
    wifi_password: str | None = None
    house_rules: str | None = None
    arrival_instructions: str | None = None
    residence_guide: str | None = None
    checkin_time: str | None = None
    checkout_time: str | None = None
    useful_contacts: str | None = None
    building_name: str | None = None
    requires_identity_scan: bool | None = None
    requires_signature: bool | None = None
    access_code_reveal_mode: str | None = None
    is_active: bool | None = None


class RoomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    room_number: str
    floor: str | None
    is_active: bool
    is_occupied: bool = False

    # Infos fixes par appartement
    address: str | None
    google_maps_url: str | None
    parking_info: str | None
    wifi_name: str | None
    wifi_password: str | None
    house_rules: str | None
    arrival_instructions: str | None
    residence_guide: str | None
    checkin_time: str | None
    checkout_time: str | None
    useful_contacts: str | None
    building_name: str | None
    requires_identity_scan: bool
    requires_signature: bool
    access_code_reveal_mode: str


class RoomOccupantOut(BaseModel):
    """Room info plus the current guest occupying it, if any."""

    room: RoomOut
    occupant: GuestOut | None = None
    checkin_status: CheckInStatus | None = None
    checkin_id: uuid.UUID | None = None
    identity_verified: bool = False
    identity_mismatch: bool = False
    signed: bool = False
    arrival_time: datetime | None = None
