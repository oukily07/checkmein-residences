import uuid

from sqlalchemy.orm import Session

from app.models.residence import Residence
from app.schemas.residence import ResidenceSettingsUpdate


def get_hotel(db: Session, residence_id: uuid.UUID) -> Hotel | None:
    return db.query(Hotel).filter(Residence.id == residence_id).first()


def update_settings(db: Session, residence_id: uuid.UUID, payload: ResidenceSettingsUpdate) -> Hotel:
    hotel = db.query(Hotel).filter(Residence.id == residence_id).first()
    if not hotel:
        raise ValueError("Residence not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(hotel, field, value)

    db.commit()
    db.refresh(hotel)
    return hotel
