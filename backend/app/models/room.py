import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class Room(UUIDPKMixin, TimestampMixin, Base):
    """Represents an apartment in the residences (Salamanca 1 & 2).

    For the rental product, each apartment has its own set of fixed info
    (wifi, address, parking, house rules, etc.) configured once at creation,
    as opposed to the residence product where these are shared across all rooms.
    """

    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("residence_id", "room_number", name="uq_room_per_residence"),)

    residence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("residences.id"), nullable=False, index=True)
    room_number: Mapped[str] = mapped_column(String(50), nullable=False)
    floor: Mapped[str | None] = mapped_column(String(50))
    is_active: Mapped[bool] = mapped_column(default=True)

    # ---- Infos fixes par appartement (configurées une seule fois à la création) ----
    # Ces champs étaient auparavant sur `Residence` dans le contexte résidence.
    # Pour Salamanca, chaque appartement meublé a ses propres caractéristiques.

    address: Mapped[str | None] = mapped_column(String(500))
    """Adresse postale complète de l'appartement."""

    google_maps_url: Mapped[str | None] = mapped_column(String(1024))
    """Lien Google Maps pour que le client trouve l'appartement facilement."""

    parking_info: Mapped[str | None] = mapped_column(Text)
    """Instructions de parking — gratuit/payant, où se garer, numéro de place."""

    wifi_name: Mapped[str | None] = mapped_column(String(255))
    wifi_password: Mapped[str | None] = mapped_column(String(255))

    house_rules: Mapped[str | None] = mapped_column(Text)
    """Règlement intérieur de l'appartement (pas de bruit après 22h, pas de
    fête, tri sélectif, etc.)."""

    arrival_instructions: Mapped[str | None] = mapped_column(Text)
    """Guide d'arrivée : comment récupérer les clés, code portail, étage,
    numéro de porte, interphone."""

    residence_guide: Mapped[str | None] = mapped_column(Text)
    """Guide de la résidence : fonctionnement des appareils (lave-linge,
    micro-ondes, climatisation), poubelles, wifi, etc. Distinct du guide
    d'arrivée (qui explique comment entrer)."""

    checkin_time: Mapped[str | None] = mapped_column(String(50))
    checkout_time: Mapped[str | None] = mapped_column(String(50))

    useful_contacts: Mapped[str | None] = mapped_column(Text)
    """Contacts utiles (nom/téléphone) — texte libre, configuré une fois par
    appartement : gardien, femme de ménage, service technique, etc."""

    building_name: Mapped[str | None] = mapped_column(String(100))
    """Regroupement visuel : "Salamanca 1" ou "Salamanca 2". Sert à grouper
    les appartements dans le dashboard plutôt que de créer une hiérarchie
    de tables supplémentaire pour 24 unités."""

    requires_identity_scan: Mapped[bool] = mapped_column(Boolean, default=True)
    """Si True, le client doit scanner sa pièce d'identité avant d'accéder
    au code d'accès (ou en parallèle). Flag pour permettre la désactivation
    si le cadre légal de la location meublée ne l'exige pas."""

    requires_signature: Mapped[bool] = mapped_column(Boolean, default=True)
    """Si True, le client doit signer le règlement intérieur. Confirmé par
    le client (CLIENT_DECISIONS.md §2) : la signature est obligatoire."""

    access_code_reveal_mode: Mapped[str] = mapped_column(
        String(20), default="after_identity"
    )
    """Mode d'affichage du code d'accès sur la page client :
    - "immediate" : visible dès l'ouverture du lien
    - "after_identity" : visible seulement après le scan de la pièce d'identité
    Confirmé par le client (CLIENT_DECISIONS.md §5) : "after_identity"."""
