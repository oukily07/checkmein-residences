import uuid

from pydantic import BaseModel, ConfigDict


class GuestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    first_name: str | None
    last_name: str | None
    email: str | None
    phone: str | None
    date_of_birth: str | None
    nationality: str | None
    gender: str | None
