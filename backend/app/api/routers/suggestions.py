from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import CallerDep
from app.db.engine import get_session_factory
from app.schemas.suggestions import SuggestionResponse
from app.services.suggestions import SuggestionService

router = APIRouter(prefix="/api", tags=["suggestions"])


def service(request: Request) -> SuggestionService:
    settings = request.app.state.settings
    return SuggestionService(
        get_session_factory(settings),
        request.app.state.commerce_clock,
        strict_open_hours=settings.enforce_open_hours,
    )


@router.get("/suggestions", response_model=SuggestionResponse)
async def suggestions(
    caller: CallerDep,
    service: Annotated[SuggestionService, Depends(service)],
    limit: int = Query(3, ge=1, le=10),
) -> SuggestionResponse:
    return SuggestionResponse.model_validate(await service.suggest(caller, limit))
