from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.deps import CallerDep
from app.db.engine import get_session_factory
from app.schemas.suggestions import SuggestionResponse
from app.services.suggestions import SuggestionService

router = APIRouter(prefix="/api", tags=["suggestions"])


def service(request: Request) -> SuggestionService:
    return SuggestionService(get_session_factory(request.app.state.settings))


@router.get("/suggestions", response_model=SuggestionResponse)
async def suggestions(
    caller: CallerDep,
    service: Annotated[SuggestionService, Depends(service)],
    limit: int = Query(3, ge=1, le=10),
) -> SuggestionResponse:
    return SuggestionResponse.model_validate(await service.suggest(caller, limit))
