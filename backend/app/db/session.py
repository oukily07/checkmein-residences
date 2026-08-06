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
# ``expire_on_commit=False`` : après COMMIT, les instances gardent leurs
# valeurs en mémoire (déjà peuplées par le flush via INSERT/UPDATE ... RETURNING).
# Avec le défaut (True), toute lecture post-commit re-déclenche une requête —
# coûteux sur Supabase où le POOLER (pgbouncer, transaction mode) facture
# ~240 ms par transaction : le POST /reservations ouvrait une 2e transaction
# (refresh + re-lecture du guest) juste pour resservir des valeurs déjà connues.
# Les sessions sont strictement request-scoped (get_db) → pas de données
# périmées d'une requête à l'autre.
SessionLocal = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
