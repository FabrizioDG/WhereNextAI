from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.config import Settings, get_settings
from app.models.schemas import HealthResponse, SearchRequest, SearchResponse
from app.providers.http import ProviderError
from app.services.discovery import LiveProvidersUnavailable, run_search

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse)
def health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    return HealthResponse(mode=settings.data_mode, version=settings.version)


@router.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest, settings: Settings = Depends(get_settings)
) -> SearchResponse:
    try:
        return await run_search(request, settings)
    except LiveProvidersUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=f"Provider error: {exc}") from exc
