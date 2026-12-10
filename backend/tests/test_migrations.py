from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.db import get_engine
from app.models import orm  # noqa: F401  register every table on Base.metadata
from app.models.base import Base

BACKEND_DIR = Path(__file__).parents[1]


def _config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    # The ini resolves it through %(here)s for the CLI; pin it for callers running elsewhere.
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return config


def _revision(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"migration_{name}", BACKEND_DIR / "migrations" / "versions" / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_baseline_tables_cover_the_models():
    baseline = _revision("0001_baseline")
    tables = baseline._tables()

    # 0001 is the schema as it was before these slices: destination_reports arrives in 0002,
    # search_jobs in 0003, usage_counters in 0004.
    assert set(tables) == set(Base.metadata.tables) - {
        "destination_reports",
        "search_jobs",
        "usage_counters",
    }

    for name, frozen in tables.items():
        model = Base.metadata.tables[name]
        assert [(column.name, column.nullable) for column in frozen.columns] == [
            (column.name, column.nullable) for column in model.columns
        ]


def test_upgrade_head_is_idempotent_on_a_database_created_by_create_all():
    # init_db already ran `create_all`, so the tables exist: the revisions must skip them and
    # still record the version, otherwise every existing local database breaks on upgrade.
    config = _config()
    command.upgrade(config, "head")
    command.upgrade(config, "head")

    engine = get_engine()
    tables = set(sa.inspect(engine).get_table_names())
    assert {"destination_reports", "search_jobs", "usage_counters", "alembic_version"} <= tables

    with engine.connect() as connection:
        revision = connection.execute(
            sa.text("SELECT version_num FROM alembic_version")
        ).scalar_one()
    assert revision == "0004"
