from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.orm import SearchRecord, User
from app.models.schemas import HistoryDetail, HistoryPage
from app.services import auth as auth_service
from app.services import history as history_service

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("", response_model=HistoryPage)
def list_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_db),
    user: User = Depends(auth_service.get_current_user),
) -> HistoryPage:
    total = (
        session.scalar(
            select(func.count())
            .select_from(SearchRecord)
            .where(SearchRecord.user_id == user.id)
        )
        or 0
    )
    records = session.scalars(
        select(SearchRecord)
        .where(SearchRecord.user_id == user.id)
        .order_by(SearchRecord.created_at.desc(), SearchRecord.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return HistoryPage(
        items=[history_service.to_summary(record) for record in records],
        total=int(total),
        limit=limit,
        offset=offset,
    )


def _owned_record(session: Session, user: User, record_id: int) -> SearchRecord:
    record = session.get(SearchRecord, record_id)
    # A foreign record is reported as missing, never as forbidden: no existence leak.
    if record is None or record.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Search history entry not found.",
        )
    return record


@router.get("/{record_id}", response_model=HistoryDetail)
def get_history_detail(
    record_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(auth_service.get_current_user),
) -> HistoryDetail:
    return history_service.to_detail(_owned_record(session, user, record_id))


@router.delete("/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_history_entry(
    record_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(auth_service.get_current_user),
) -> None:
    session.delete(_owned_record(session, user, record_id))
    session.commit()
