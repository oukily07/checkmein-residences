import uuid

from sqlalchemy.orm import Session

from app.models.residence import Residence
from app.schemas.residence import ResidenceSettingsUpdate


def get_residence(db: Session, residence_id: uuid.UUID) -> Residence | None:
    return db.query(Residence).filter(Residence.id == residence_id).first()


def update_settings(db: Session, residence_id: uuid.UUID, payload: ResidenceSettingsUpdate) -> Residence:
    residence = db.query(Residence).filter(Residence.id == residence_id).first()
    if not residence:
        raise ValueError("Residence not found")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(residence, field, value)

    db.commit()
    db.refresh(residence)
    return residence
