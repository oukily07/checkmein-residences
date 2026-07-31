import uuid

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import get_current_residence_id, require_role
from app.db.session import get_db
from app.models.staff_profile import StaffRole
from app.schemas.auth import CurrentUser
from app.schemas.residence import ResidenceOut, ResidenceSettingsUpdate
from app.services import residence_service, storage_service

router = APIRouter()


@router.get("/me", response_model=ResidenceOut)
def get_my_residence(residence_id: uuid.UUID = Depends(get_current_residence_id), db: Session = Depends(get_db)):
    return residence_service.get_residence(db, residence_id)


@router.patch("/me", response_model=ResidenceOut)
def update_my_residence(
    payload: ResidenceSettingsUpdate,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    _admin: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    return residence_service.update_settings(db, residence_id, payload)


@router.post("/me/logo", response_model=ResidenceOut)
async def upload_residence_logo(
    file: UploadFile,
    residence_id: uuid.UUID = Depends(get_current_residence_id),
    _admin: CurrentUser = Depends(require_role(StaffRole.ADMIN)),
    db: Session = Depends(get_db),
):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image")

    image_bytes = await file.read()
    if len(image_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large — max 5 MB")

    logo_url = storage_service.upload_residence_logo(residence_id, image_bytes, file.content_type)
    return residence_service.update_settings(db, residence_id, ResidenceSettingsUpdate(logo_url=logo_url))
