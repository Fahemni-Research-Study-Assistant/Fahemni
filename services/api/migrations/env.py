from logging.config import fileConfig

from alembic import context

from app import models
from app import audio_models  # noqa: F401 - register Week 4 metadata
from app import study_models  # noqa: F401 — register Week 2 metadata
from app import workflow_models  # noqa: F401 - register Week 3 metadata
from app.database import engine


config = context.config

if config.config_file_name:
    fileConfig(config.config_file_name)

target_metadata = models.Base.metadata


def run_migrations_offline():
    context.configure(
        url=engine.url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
