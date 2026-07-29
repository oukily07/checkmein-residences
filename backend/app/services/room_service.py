import secrets
import string
import uuid

from sqlalchemy.orm import Session

from app.models.qrcode import QRCode
from app.models.room import Room


def _generate_code(length: int = 6) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def create_room_with_qr(db: Session, residence_id: uuid.UUID, room_number: str, floor: str | None) -> tuple[Room, QRCode]:
    room = Room(residence_id=residence_id, room_number=room_number, floor=floor)
    db.add(room)
    db.flush()  # get room.id without committing

    code = _generate_code()
    # extremely unlikely collision, but guard anyway
    while db.query(QRCode).filter(QRCode.code == code).first():
        code = _generate_code()

    qr = QRCode(residence_id=residence_id, room_id=room.id, code=code)
    db.add(qr)
    db.commit()
    db.refresh(room)
    db.refresh(qr)
    return room, qr


def regenerate_qr(db: Session, residence_id: uuid.UUID, room_id: uuid.UUID) -> QRCode:
    """Deactivates the old QR and issues a new one — never mutates a
    printed code in place, so historical scans stay traceable."""
    old = (
        db.query(QRCode)
        .filter(QRCode.room_id == room_id, QRCode.hotel_id == residence_id, QRCode.is_active.is_(True))
        .first()
    )
    if old:
        old.is_active = False

    code = _generate_code()
    while db.query(QRCode).filter(QRCode.code == code).first():
        code = _generate_code()

    new_qr = QRCode(residence_id=residence_id, room_id=room_id, code=code)
    db.add(new_qr)
    db.commit()
    db.refresh(new_qr)
    return new_qr


def resolve_qr_code(db: Session, code: str) -> QRCode | None:
    return db.query(QRCode).filter(QRCode.code == code, QRCode.is_active.is_(True)).first()


def resolve_qr_code_by_room(db: Session, room_id: uuid.UUID) -> QRCode | None:
    return db.query(QRCode).filter(QRCode.room_id == room_id, QRCode.is_active.is_(True)).first()
