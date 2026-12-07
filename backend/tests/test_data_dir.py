from __future__ import annotations

import os
import shutil
from pathlib import Path

from app.config import get_settings
from app.db import resolve_database_url
from app.services.usage import get_usage_service


def test_data_dir_drives_the_default_database_and_the_usage_counters(monkeypatch):
    """A mounted disk (DATA_DIR) must capture both the SQLite file and the usage counters."""
    directory = Path(__file__).parents[1] / "data" / f"data-dir-test-{os.urandom(4).hex()}"
    directory.mkdir(parents=True)
    monkeypatch.setenv("DATA_DIR", str(directory))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_settings.cache_clear()
    get_usage_service.cache_clear()
    try:
        expected_db = f"sqlite:///{(directory / 'wherenext.db').as_posix()}"
        assert resolve_database_url(None) == expected_db
        assert get_usage_service().directory == directory / "usage"
    finally:
        get_settings.cache_clear()
        get_usage_service.cache_clear()
        shutil.rmtree(directory, ignore_errors=True)
