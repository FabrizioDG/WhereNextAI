from __future__ import annotations

import os
import shutil
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.models import orm  # noqa: F401  register every table on Base.metadata
from app.models.base import Base
from app.models.orm import SearchRecord, User
from app.services.auth import create_user
from scripts.copy_to_postgres import copy_all


def test_copy_preserves_rows_ids_and_is_idempotent():
    directory = Path(__file__).parents[1] / "data" / f"copy-test-{os.urandom(4).hex()}"
    directory.mkdir(parents=True)
    source_url = f"sqlite:///{(directory / 'source.db').as_posix()}"
    target_url = f"sqlite:///{(directory / 'target.db').as_posix()}"
    try:
        source = create_engine(source_url)
        Base.metadata.create_all(source)
        with sessionmaker(bind=source)() as session:
            user = create_user(
                email="owner@example.com", display_name="Owner", password="owner-password"
            )
            session.add(user)
            session.commit()
            session.add(
                SearchRecord(
                    user_id=user.id,
                    created_at=1,
                    title="Milan in March",
                    request_json="{}",
                    response_json="{}",
                    mode="fixture",
                    candidate_count=3,
                    shortlisted_count=0,
                )
            )
            session.commit()

        first = copy_all(source_url, target_url)

        assert first["users"] == (1, 1)
        assert first["search_history"] == (1, 1)
        target = create_engine(target_url)
        with target.connect() as connection:
            assert connection.scalar(select(SearchRecord.user_id)) == 1
            # the copied row keeps its id, so the foreign keys still match
            assert connection.scalar(select(User.id)) == 1

        # a second run must not duplicate anything
        copy_all(source_url, target_url)
        with target.connect() as connection:
            assert connection.scalar(select(func.count()).select_from(SearchRecord)) == 1
            assert connection.scalar(select(func.count()).select_from(User)) == 1
    finally:
        shutil.rmtree(directory, ignore_errors=True)
