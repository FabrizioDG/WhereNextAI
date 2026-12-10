from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, get_settings
from app.models.orm import User
from app.models.schemas import UsageItem, UsageResponse
from app.services.auth import get_current_user
from app.services.deepseek_balance import DeepSeekBalanceService, get_balance_service
from app.services.provider_usage import (
    ProviderUsage,
    ProviderUsageService,
    get_provider_usage_service,
)
from app.services.usage import PeriodicUsage, UsageService, get_usage_service

router = APIRouter(prefix="/api/usage", tags=["usage"])
logger = logging.getLogger(__name__)


def _resolve(
    counter: PeriodicUsage,
    reported: ProviderUsage | None,
    configured_cap: int,
) -> tuple[int, int]:
    """Provider-reported usage wins; the local counter is the offline fallback.

    The provider value is written back so the per-run budget checks read the same number as the
    header, instead of a counter that restarted with the last deployment.
    """
    if reported is None:
        return counter.count(), configured_cap
    limit = configured_cap
    if reported.limit is not None:
        limit = min(configured_cap, reported.limit) if configured_cap > 0 else reported.limit
    try:
        if counter.count() != reported.used:
            counter.set(reported.used)
    except SQLAlchemyError:
        logger.warning("Could not persist %s usage in the database", counter.provider)
    return reported.used, limit


@router.get("", response_model=UsageResponse)
async def usage(
    settings: Settings = Depends(get_settings),
    service: UsageService = Depends(get_usage_service),
    provider_usage: ProviderUsageService = Depends(get_provider_usage_service),
    balance_service: DeepSeekBalanceService = Depends(get_balance_service),
    _user: User = Depends(get_current_user),
) -> UsageResponse:
    reported, balance = await asyncio.gather(
        provider_usage.get(settings), balance_service.get(settings)
    )
    serpapi_used, serpapi_limit = _resolve(
        service.serpapi, reported.get("serpapi"), settings.serpapi_monthly_cap
    )
    tavily_used, tavily_limit = _resolve(
        service.tavily, reported.get("tavily"), settings.tavily_monthly_cap
    )
    return UsageResponse(
        generated_at=datetime.now(UTC),
        items=[
            UsageItem(
                provider="serpapi",
                label="SerpApi searches",
                used=serpapi_used,
                limit=serpapi_limit,
                unit="searches",
                period="month",
            ),
            UsageItem(
                provider="tavily",
                label="Tavily credits",
                used=tavily_used,
                limit=tavily_limit,
                unit="credits",
                period="month",
            ),
            UsageItem(
                provider="open_meteo",
                label="Open-Meteo requests",
                used=service.openmeteo.count(),
                limit=settings.open_meteo_daily_request_cap,
                unit="requests",
                period="day",
                approximate=True,
            ),
        ],
        balances=[balance] if balance is not None else [],
    )
