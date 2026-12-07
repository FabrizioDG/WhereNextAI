from __future__ import annotations

import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.models.orm import User
from app.models.schemas import HealthResponse, SearchRequest, SearchResponse
from app.providers.http import ProviderError
from app.services.auth import get_current_user
from app.services.discovery import LiveProvidersUnavailable, run_search
from app.services.history import record_search

router = APIRouter(prefix="/api")
logger = logging.getLogger(__name__)


@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(
        mode=settings.data_mode,
        version=settings.version,
        hotels_enabled=settings.hotel_estimates_enabled,
    )


@router.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    settings: Settings = Depends(get_settings),
    session: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SearchResponse:
    # New searches must start in the future. Stored history is exempt: it is reopened
    # later, when its original dates are legitimately in the past.
    if request.earliest_departure < date.today():
        raise HTTPException(
            status_code=422, detail="earliest_departure must not be in the past"
        )
    try:
        response = await run_search(request, settings)
    except LiveProvidersUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=f"Provider error: {exc}") from exc

    # A history write failure must not throw away a paid, successful search.
    try:
        record_search(session, user, request, response, settings)
    except SQLAlchemyError:
        logger.exception("Could not save search history for user %s", user.id)
        session.rollback()
    return response
