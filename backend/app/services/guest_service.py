import uuid

from sqlalchemy.orm import Session

from app.models.guest import Guest
from app.schemas.guest import GuestRegistrationInput


def create_guest_shell(db: Session, residence_id: uuid.UUID, payload: GuestRegistrationInput) -> Guest:
    """Step 3: create the guest row from the manually-entered fields.
    Identity fields get filled in later by the OCR step."""
    guest = Guest(residence_id=residence_id, email=payload.email, phone=payload.phone)
    db.add(guest)
    db.commit()
    db.refresh(guest)
    return guest
