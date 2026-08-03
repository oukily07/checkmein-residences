from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

# Runtime app queries go through the pooled connection (pgbouncer, port
# 6543) — fine for simple selects/inserts. Migrations use the direct
# connection instead; see alembic/env.py.
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    # Fail fast instead of hanging forever on an unreachable host (e.g. a
    # blackholed IPv6 route from the host to the Supabase pooler) — a silent
    # connect hang is what made Railway's healthcheck fail with no log.
    connect_args={"connect_timeout": 15},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
