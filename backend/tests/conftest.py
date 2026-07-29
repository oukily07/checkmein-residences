"""Fixtures partagées pour les tests d'intégration de l'OCR et de l'API."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

# Chemin absolu vers le dossier tests/fixtures/
FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def cnie_recto_bytes() -> bytes:
    return (FIXTURES_DIR / "cnie_maroc_recto.png").read_bytes()


@pytest.fixture(scope="session")
def cnie_verso_bytes() -> bytes:
    return (FIXTURES_DIR / "cnie_maroc_verso.png").read_bytes()


@pytest.fixture(scope="session")
def synthetic_passport_bytes() -> bytes:
    return (FIXTURES_DIR / "synthetic_passport.png").read_bytes()


@pytest.fixture(scope="session")
def synthetic_cnie_td1_bytes() -> bytes:
    return (FIXTURES_DIR / "synthetic_cnie_td1.png").read_bytes()


@pytest.fixture(scope="module")
def client() -> Generator[TestClient, None, None]:
    """FastAPI TestClient configuré pour les endpoints qui n'ont pas besoin
    de base de données (verify-field, etc.).

    Les endpoints qui ont un paramètre ``db = Depends(get_db)`` non utilisé
    sont overridés pour éviter une connexion PostgreSQL réelle.
    """
    from app.db.session import get_db

    # Override get_db avec un mock — l'endpoint verify-field n'utilise pas db
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
