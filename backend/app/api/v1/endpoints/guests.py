import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_residence_id
from app.db.session import get_db
from app.models.guest import Guest
from app.schemas.guest import GuestOut

router = APIRouter()


@router.get("", response_model=list[GuestOut])
def list_guests(
    search: str | None = None,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    db: Session = Depends(get_db),
):
    query = db.query(Guest).filter(Guest.residence_id == residence_id)
    if search:
        like = f"%{search}%"
        query = query.filter((Guest.first_name.ilike(like)) | (Guest.last_name.ilike(like)) | (Guest.email.ilike(like)))
    return query.order_by(Guest.created_at.desc()).all()
