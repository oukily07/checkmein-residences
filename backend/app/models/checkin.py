import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class CheckInStatus(str, enum.Enum):
    PENDING = "pending"
    LINK_SENT = "link_sent"
    LINK_FAILED = "link_failed"
    LINK_OPENED = "link_opened"
    IDENTITY_VERIFIED = "identity_verified"
    SIGNED = "signed"
    COMPLETED = "completed"
    EXPIRED = "expired"  # lien expiré ou annulé — jamais arrivé à COMPLETED
    CANCELLED = "cancelled"  # annulé par l'hôte après envoi


class CheckIn(UUIDPKMixin, TimestampMixin, Base):
    """Represents a booking/reservation in the rental product.

    Dans l'ancien contexte hôtel, un CheckIn était initié par le guest
    qui scannait un QR code. Dans le nouveau contexte résidence meublée,
    c'est l'hôte qui crée la réservation depuis le dashboard (POST /reservations).

    Le modèle conserve le nom CheckIn pour des raisons de compatibilité
    minimale, mais son rôle a fondamentalement changé : il représente
    désormais une réservation avec un lien sécurisé envoyé au client.
    """

    __tablename__ = "check_ins"

    # Composite indexes du hot path dashboard hôte : la liste paginée filtre
    # par residence_id et trie par created_at DESC (migration 0009).
    # Un index (residence_id, created_at DESC) évite le filesort Postgres sur
    # chaque page ; (residence_id, status) rend le filtre ?status= index-driven.
    __table_args__ = (
        Index("ix_check_ins_residence_created_at", "residence_id", text("created_at DESC")),
        Index("ix_check_ins_residence_status", "residence_id", "status"),
    )

    residence_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("residences.id"), nullable=False, index=True)
    room_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("rooms.id"), nullable=False, index=True)
    guest_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("guests.id"), nullable=False, index=True)
    created_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    number_of_guests: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[CheckInStatus] = mapped_column(Enum(CheckInStatus, values_callable=lambda x: [e.value for e in x]), default=CheckInStatus.PENDING)
    arrival_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # ---- Nouveaux champs pour le contexte résidence meublée ----

    access_code: Mapped[str] = mapped_column(String(50), nullable=False)
    """Code d'accès TTLock collé par l'hôte lors de la création de la
    réservation. Affiché au client sur sa page sécurisée."""

    checkin_date: Mapped[date | None] = mapped_column(Date)
    checkout_date: Mapped[date | None] = mapped_column(Date)
    """Dates de séjour — optionnelles mais recommandées. Permettent de :
    - Réviser la logique d'expiration du lien (valide jusqu'à checkout + marge)
    - Éviter les conflits de réservation sur un même appartement
    - Afficher les bonnes dates sur la page client
    """

    stay_duration: Mapped[int | None] = mapped_column(Integer)
    """Durée du séjour en jours — utilisée pour:
    - Envoyer les rappels de checkout la veille
    - Calculer automatiquement checkout_date si non fournie
    - Afficher la durée dans le tableau de bord admin
    """

    booking_reference: Mapped[str | None] = mapped_column(String(100))
    """Référence de réservation Booking.com, Airbnb, etc. Saisie facultative
    par l'hôte pour pouvoir retrouver la réservation externe."""

    guest_phone: Mapped[str] = mapped_column(String(50), nullable=False)
    guest_email: Mapped[str | None] = mapped_column(String(255))
    """Dénormalisation du contact guest pour pouvoir envoyer le lien WhatsApp
    même si le Guest n'a pas encore été créé/complété. Le phone est requis
    (WhatsApp), l'email est optionnel (cf. brief client)."""

    link_token: Mapped[str | None] = mapped_column(String(100), unique=True)
    """Token unique pour le lien client (remplace l'ancien mécanisme de QR
    code). Le lien client est de la forme /r/{link_token}."""

    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    """Date d'envoi du lien WhatsApp au client. Permet de savoir si le lien
    a été envoyé même si le statut n'a pas été mis à jour."""

    delivery_status: Mapped[str | None] = mapped_column(String(50))
    """Statut de livraison du message WhatsApp : 'sent', 'delivered', 'failed'.
    Mis à jour par le webhook Infobip."""

    language: Mapped[str | None] = mapped_column(String(10))
    """Langue choisie par le client sur sa page (fr/en/es/de/ar). Capturée
    quand le client ouvre son lien (`?lang=` sur resolve_booking_link) et
    utilisée pour envoyer les emails (rappel, confirmation) dans sa langue.
    None → les emails tombent en français (langue par défaut)."""
