import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from alembic import context

# Импортируем метаданные наших моделей — чтобы Alembic знал схему
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # корень проекта

from db import Base  # твой db.py

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Строка подключения из окружения, а не из alembic.ini
db_url = os.getenv("DATABASE_URL", "sqlite:///./shelter.db")
config.set_main_option("sqlalchemy.url", db_url)

# Говорим Alembic, за какой схемой следить
target_metadata = Base.metadata


def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            # чтобы PostgreSQL корректно понимал русский текст при автогенерации
            render_as_batch=db_url.startswith("sqlite"),
        )
        with context.begin_transaction():
            context.run_migrations()


def run_migrations_offline():
    context.configure(
        url=db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=db_url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
