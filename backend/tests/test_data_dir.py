from __future__ import annotations

import os
import shutil
from pathlib import Path

from app.config import get_settings
from app.db import resolve_database_url


def test_data_dir_drives_the_default_database(monkeypatch):
    """A mounted disk (DATA_DIR) must capture the SQLite file when DATABASE_URL is unset."""
    directory = Path(__file__).parents[1] / "data" / f"data-dir-test-{os.urandom(4).hex()}"
    directory.mkdir(parents=True)
    monkeypatch.setenv("DATA_DIR", str(directory))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    get_settings.cache_clear()
    try:
        expected_db = f"sqlite:///{(directory / 'wherenext.db').as_posix()}"
        assert resolve_database_url(None) == expected_db
    finally:
        get_settings.cache_clear()
        shutil.rmtree(directory, ignore_errors=True)
