"""Competition evaluation token contract."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Response

from app.api.deps import AuthDep, limit_eval
from app.schemas.auth import EvalRequest, EvalResponse

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@router.post("/token", response_model=EvalResponse, dependencies=[Depends(limit_eval)])
async def eval_token(data: EvalRequest, response: Response, service: AuthDep) -> EvalResponse:
    token, unknown = await service.create_eval(data)
    if unknown:
        response.headers["X-Twiggy-Unrecognized-Allergens"] = ", ".join(
            quote(value, safe=" ") for value in unknown
        )
    return EvalResponse(token=token)
