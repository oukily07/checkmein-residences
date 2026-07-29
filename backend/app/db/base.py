from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Shared declarative base. Import every model module in db/base_all.py
    so Alembic's autogenerate can see them."""
    pass
