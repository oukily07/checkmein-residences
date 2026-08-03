from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import settings
from app.db.base_all import Base  # imports every model so autogenerate sees them

config = context.config

# Use the DIRECT connection for migrations, not the pooled one — pgbouncer
# transaction-mode pooling breaks DDL that spans statements (CONCURRENTLY
# index builds, CREATE FUNCTION + DO $$ blocks). Runtime app queries use the
# pooled DATABASE_URL instead; see app/db/session.py.
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL_MIGRATIONS)

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True, dialect_opts={"paramstyle": "named"})
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        # Fail fast on an unreachable host instead of hanging on the TCP
        # connect — a silent connect hang made the Railway healthcheck time
        # out with no log beyond the Alembic context lines.
        connect_args={"connect_timeout": 15},
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
