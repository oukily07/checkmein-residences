import uuid

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class Residence(UUIDPKMixin, TimestampMixin, Base):
    """Tenant / compte opérateur — "Résidences Salamanca" dans son ensemble.

    Dans le contexte résidence meublée, ce modèle est réduit aux seuls
    champs du compte propriétaire. Les infos pratiques (WiFi, adresse,
    parking, règlement intérieur, etc.) sont désormais sur `Room`
    (un niveau plus bas, par appartement).
    """

    __tablename__ = "residences"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    logo_url: Mapped[str | None] = mapped_column(String(1024))
    welcome_message: Mapped[str | None] = mapped_column(String(1024))

    # Les champs suivants ont été déplacés vers `Room` (wifi_name,
    # wifi_password, checkout_time) ou retirés (breakfast_hours,
    # lunch_hours, dinner_hours, pool_hours, gym_hours) car sans objet
    # pour une résidence meublée sans services hôteliers.

    reception_phone: Mapped[str | None] = mapped_column(String(50))
    """Numéro de contact général de la résidence (affiché au client)."""

    whatsapp_number: Mapped[str | None] = mapped_column(String(50))
    """Numéro d'envoi Infobip WhatsApp — pas celui du client."""

    emergency_contact: Mapped[str | None] = mapped_column(String(50))

    is_active: Mapped[bool] = mapped_column(default=True)
