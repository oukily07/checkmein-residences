import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models.checkin import CheckInStatus
from app.schemas.guest import GuestOut


class BookingCreateInput(BaseModel):
    """Payload pour la création de réservation par l'hôte (POST /reservations).

    Dans le contexte Salamanca (résidences meublées, horaires fixes), il n'y a
    pas de dates de séjour par réservation — seulement des horaires de
    check-in/check-out configurés par appartement. L'hôte fournit le nom et le
    téléphone du voyageur (obligatoires) : WhatsApp (Infobip) est le canal
    d'envoi principal du lien, l'email (Resend) est le repli optionnel.
    """
    room_id: uuid.UUID
    access_code: str = Field(..., min_length=1, max_length=50, description="Code TTLock collé par l'hôte")
    guest_name: str = Field(..., min_length=1, max_length=255, description="Nom complet du voyageur (pour personnaliser le message)")
    guest_phone: str = Field(..., min_length=8, max_length=16, description="Numéro de téléphone du client (canal WhatsApp)")
    guest_email: EmailStr | None = Field(
        default=None,
        description="Email du client — optionnel. WhatsApp (téléphone) est le canal principal d'envoi du lien, l'email sert de repli",
    )
    number_of_guests: int = Field(default=1, ge=1, le=20)
    stay_duration: int | None = Field(default=None, ge=1, le=365, description="Durée du séjour en jours (pour rappels/check-out)")
    checkin_date: date | None = Field(default=None, description="Date d'arrivée (YYYY-MM-DD)")
    checkout_date: date | None = Field(default=None, description="Date de départ (YYYY-MM-DD)")


class BookingUpdateInput(BaseModel):
    """Payload pour la modification d'une réservation (PATCH /reservations/{id}).

    Tous les champs sont optionnels — seuls les champs fournis sont mis à jour.
    Une valeur `null` explicite efface un champ effaçable (checkin_date,
    checkout_date, stay_duration).
    """
    room_id: uuid.UUID | None = None
    access_code: str | None = Field(default=None, min_length=1, max_length=50)
    guest_name: str | None = Field(default=None, min_length=1, max_length=255)
    guest_phone: str | None = Field(default=None, min_length=8, max_length=16)
    guest_email: EmailStr | None = None
    number_of_guests: int | None = Field(default=None, ge=1, le=20)
    stay_duration: int | None = Field(default=None, ge=1, le=365, description="Durée du séjour en jours")
    checkin_date: date | None = Field(default=None, description="Date d'arrivée (YYYY-MM-DD)")
    checkout_date: date | None = Field(default=None, description="Date de départ (YYYY-MM-DD)")


class BookingOut(BaseModel):
    """Sortie pour le dashboard hôte — une réservation."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    room_id: uuid.UUID
    guest_id: uuid.UUID
    created_by_staff_id: uuid.UUID | None
    status: CheckInStatus
    number_of_guests: int
    stay_duration: int | None = None
    checkin_date: date | None = None
    checkout_date: date | None = None
    access_code: str
    guest_name: str | None  # from Guest.first_name
    guest_phone: str
    guest_email: str | None
    sent_at: datetime | None
    delivery_status: str | None
    booking_url: str | None
    arrival_time: datetime | None
    created_at: datetime


class BookingListOut(BaseModel):
    """Résumé d'une réservation pour la liste du dashboard."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    room_number: str
    building_name: str | None = None
    guest_first_name: str | None
    guest_last_name: str | None
    guest_phone: str
    status: CheckInStatus
    stay_duration: int | None = None
    checkin_date: date | None = None
    checkout_date: date | None = None
    identity_verified: bool
    signed: bool
    access_code: str
    sent_at: datetime | None
    delivery_status: str | None
    booking_url: str | None
    created_at: datetime


class BookingDetailOut(BaseModel):
    """Détail complet d'une réservation pour la page détail."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    room_id: uuid.UUID
    guest_id: uuid.UUID
    created_by_staff_id: uuid.UUID | None
    status: CheckInStatus
    number_of_guests: int
    stay_duration: int | None = None
    checkin_date: date | None = None
    checkout_date: date | None = None
    access_code: str
    guest_phone: str
    guest_email: str | None
    sent_at: datetime | None
    delivery_status: str | None
    booking_url: str | None
    arrival_time: datetime | None
    created_at: datetime
    updated_at: datetime | None

    # Renseignements client
    guest_first_name: str | None
    guest_last_name: str | None

    # Appartement
    room_number: str
    building_name: str | None
    floor: str | None
    address: str | None
    wifi_name: str | None
    wifi_password: str | None
    checkin_time: str | None
    checkout_time: str | None
    parking_info: str | None

    # Statuts
    identity_verified: bool
    signed: bool
    identity_doc_type: str | None
    identity_doc_number: str | None
    identity_confirmed_at: datetime | None


class PaginatedBookingList(BaseModel):
    """Liste paginée des réservations."""
    items: list[BookingListOut]
    total: int
    page: int
    per_page: int
    total_pages: int


class CheckInOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    room_id: uuid.UUID
    guest_id: uuid.UUID
    status: CheckInStatus
    number_of_guests: int
    arrival_time: datetime | None


class ReceptionCheckInOut(BaseModel):
    """What the reception dashboard renders per check-in card."""
    id: uuid.UUID
    room_number: str
    status: CheckInStatus
    guest: GuestOut
    identity_verified: bool
    identity_mismatch: bool
    signed: bool
    arrival_time: datetime | None


class IdentityConfirmInput(BaseModel):
    """Step 4 — guest confirms OCR-extracted fields before saving.

    Une seule pièce d'identité par réservation (client Salamanca).

    Bornes alignées sur les colonnes String(255) de la table guests : un
    champ démesuré échouerait en 500 à l'insertion (violation de contrainte)
    ; la validation le refuse proprement en 422. ``first_name``/``last_name``
    sont requis (le portail de sécurité du nom les confronte au réservé).
    """
    first_name: str = Field(..., min_length=1, max_length=255)
    last_name: str = Field(..., min_length=1, max_length=255)
    date_of_birth: str | None = Field(default=None, max_length=30)
    nationality: str | None = Field(default=None, max_length=100)
    gender: str | None = Field(default=None, max_length=30)
    document_number: str | None = Field(default=None, max_length=50)
    expiration_date: str | None = Field(default=None, max_length=30)
    override_name_gate: bool = Field(
        default=False,
        description="Le guest a explicitement cliqué « Continuer quand même » après "
        "un refus du portail nom (409). Sans ce drapeau, un nom scanné/typé qui ne "
        "correspond pas au réservé bloque (le voyageur reste coincé, sans issue). "
        "Avec, on procède MAIS le document est marqué mismatch pour que l'hôte le "
        "revoie — la sécurité devient de la transparence, jamais un cul-de-sac.",
    )


class SignatureInput(BaseModel):
    image_base64: str = Field(..., max_length=500_000, description="Base64-encoded signature image (~375 KB max)")
    accepted_terms: bool
    accepted_privacy_policy: bool


class IdentityConfirmOut(CheckInOut):
    """Returned from POST /checkins/public/{id}/identity/confirm. Frontend
    can use `has_mismatch` to show a lightweight "please double-check
    your details" note — this never blocks check-in, it's informational
    for both guest and reception."""
    has_mismatch: bool
    mismatch_fields: dict[str, bool]


class VerifyFieldInput(BaseModel):
    """Stateless Levenshtein-based field verification.

    The frontend has the OCR result from the upload step — it passes both
    the user's typed input and the OCR value so the server can compute a
    normalised edit distance and return a suggestion when the user is close
    to what the scan actually read.
    """
    field: str
    user_input: str | None = None
    ocr_value: str | None = None


class VerifyFieldOut(BaseModel):
    """Result of a field-level verification."""
    field: str
    match: bool | None
    distance: int | None
    suggestion: str | None
