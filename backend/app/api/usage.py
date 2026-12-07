from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.models.orm import User
from app.models.schemas import UsageItem, UsageResponse
from app.services.auth import get_current_user
from app.services.deepseek_balance import DeepSeekBalanceService, get_balance_service
from app.services.usage import UsageService, get_usage_service

router = APIRouter(prefix="/api/usage", tags=["usage"])


@router.get("", response_model=UsageResponse)
async def usage(
    settings: Settings = Depends(get_settings),
    service: UsageService = Depends(get_usage_service),
    balance_service: DeepSeekBalanceService = Depends(get_balance_service),
    _user: User = Depends(get_current_user),
) -> UsageResponse:
    balance = await balance_service.get(settings)
    return UsageResponse(
        generated_at=datetime.now(UTC),
        items=[
            UsageItem(
                provider="serpapi",
                label="SerpApi searches",
                used=service.serpapi.count(),
                limit=settings.serpapi_monthly_cap,
                unit="searches",
                period="month",
            ),
            UsageItem(
                provider="tavily",
                label="Tavily credits",
                used=service.tavily.count(),
                limit=settings.tavily_monthly_cap,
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
