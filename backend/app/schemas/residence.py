import uuid

from pydantic import BaseModel, ConfigDict


class ResidenceSettingsUpdate(BaseModel):
    """Mise à jour des paramètres du compte opérateur.

    Les champs retirés (wifi_name, wifi_password, breakfast_hours, etc.)
    ont été déplacés au niveau de chaque `Room` (appartement) — voir
    schemas/room.py:RoomUpdate.
    """
    name: str | None = None
    logo_url: str | None = None
    welcome_message: str | None = None
    reception_phone: str | None = None
    whatsapp_number: str | None = None
    emergency_contact: str | None = None


class ResidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    logo_url: str | None
    welcome_message: str | None
    reception_phone: str | None
    whatsapp_number: str | None
    emergency_contact: str | None
    is_active: bool


class ResidencePublicOut(BaseModel):
    """Subset exposed on the unauthenticated guest welcome page."""
    model_config = ConfigDict(from_attributes=True)

    name: str
    logo_url: str | None
    welcome_message: str | None
    reception_phone: str | None
    emergency_contact: str | None
