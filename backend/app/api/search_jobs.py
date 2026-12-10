from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models.orm import User
from app.models.schemas import SearchJobStart, SearchJobState, SearchRequest
from app.services import auth as auth_service
from app.services import search_jobs
from app.services.search_jobs import SearchJobNotFound

router = APIRouter(prefix="/api/search", tags=["search-jobs"])
logger = logging.getLogger(__name__)

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    # nginx and similar proxies buffer text/event-stream unless told not to.
    "X-Accel-Buffering": "no",
}


@router.post("/jobs", status_code=status.HTTP_202_ACCEPTED, response_model=SearchJobStart)
async def start_search_job(
    request: SearchRequest,
    settings: Settings = Depends(get_settings),
    session: Session = Depends(get_db),
    user: User = Depends(auth_service.get_current_user),
) -> SearchJobStart:
    # New searches must start in the future. Stored history is exempt: it is reopened
    # later, when its original dates are legitimately in the past.
    if request.earliest_departure < date.today():
        raise HTTPException(
            status_code=422,
            detail="earliest_departure must not be in the past",
        )
    job = search_jobs.start_job(session, user, request, settings)
    return SearchJobStart(id=job.id, status=job.status)


@router.get("/jobs/{job_id}", response_model=SearchJobState)
def get_search_job(
    job_id: str,
    session: Session = Depends(get_db),
    user: User = Depends(auth_service.get_current_user),
) -> SearchJobState:
    try:
        job = search_jobs.owned_job(session, user, job_id)
    except SearchJobNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Search job not found."
        ) from exc
    return SearchJobState.model_validate(search_jobs.job_state(job))


@router.get("/jobs/{job_id}/events")
def stream_search_job(
    job_id: str,
    session: Session = Depends(get_db),
    user: User = Depends(auth_service.get_current_user),
) -> StreamingResponse:
    try:
        search_jobs.owned_job(session, user, job_id)
    except SearchJobNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Search job not found."
        ) from exc
    # The generator opens its own sessions: this request session closes with the response.
    return StreamingResponse(
        search_jobs.event_stream(job_id),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
