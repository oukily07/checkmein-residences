import uuid

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import Annotated


class GuestRegistrationInput(BaseModel):
    """Step 3 — what the guest types in manually.

    Note: dans le contexte résidence meublée, ce schéma n'est plus utilisé
    par le flux public (c'est l'hôte qui saisit ces infos). Il est conservé
    pour compatibilité mais l'email est désormais optionnel.
    """
    email: str | None = Field(default=None, max_length=255)
    phone: Annotated[str, StringConstraints(pattern=r"^\+[1-9]\d{6,14}$", min_length=8, max_length=16)]
    number_of_guests: int = Field(default=1, ge=1, le=20)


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
