from __future__ import annotations

import time
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.orm import SearchRecord, User
from app.models.schemas import HistoryDetail, HistorySummary, SearchRequest, SearchResponse


def search_title(request: SearchRequest) -> str:
    """Short, human-readable label for a history row, built deterministically."""
    if request.country:
        destination = f"→ {request.country}"
    elif request.continent:
        destination = f"→ {request.continent}"
    else:
        destination = "→ anywhere"
    title = (
        f"{', '.join(request.origin_airports)} {destination} · "
        f"{request.duration_min}–{request.duration_max} nights · "
        f"€{request.budget_per_person_eur:.0f} pp"
    )
    return title[:200]


def record_search(
    session: Session,
    user: User,
    request: SearchRequest,
    response: SearchResponse,
    settings: Settings,
) -> SearchRecord:
    """Persist the request and the full rendered response, then prune old entries."""
    record = SearchRecord(
        user_id=user.id,
        created_at=int(time.time()),
        title=search_title(request),
        request_json=request.model_dump_json(),
        response_json=response.model_dump_json(),
        mode=response.mode,
        candidate_count=len(response.candidates),
        shortlisted_count=sum(1 for candidate in response.candidates if candidate.shortlisted),
    )
    session.add(record)
    session.flush()

    keep = max(1, settings.history_max_per_user)
    stale_ids = session.scalars(
        select(SearchRecord.id)
        .where(SearchRecord.user_id == user.id)
        .order_by(SearchRecord.created_at.desc(), SearchRecord.id.desc())
        .offset(keep)
    ).all()
    if stale_ids:
        session.execute(delete(SearchRecord).where(SearchRecord.id.in_(stale_ids)))
    session.commit()
    return record


def to_summary(record: SearchRecord) -> HistorySummary:
    # Stored searches are re-validated when reopened, possibly long after their dates.
    request = SearchRequest.model_validate_json(record.request_json)
    return HistorySummary(
        id=record.id,
        created_at=datetime.fromtimestamp(record.created_at, tz=UTC),
        title=record.title,
        origin_airports=request.origin_airports,
        earliest_departure=request.earliest_departure,
        latest_return=request.latest_return,
        duration_min=request.duration_min,
        duration_max=request.duration_max,
        travelers=request.travelers,
        budget_per_person_eur=request.budget_per_person_eur,
        budget_scope=request.budget_scope,
        mode=record.mode,
        candidate_count=record.candidate_count,
        shortlisted_count=record.shortlisted_count,
    )


def to_detail(record: SearchRecord) -> HistoryDetail:
    summary = to_summary(record)
    return HistoryDetail(
        **summary.model_dump(),
        request=SearchRequest.model_validate_json(record.request_json),
        response=SearchResponse.model_validate_json(record.response_json),
    )
