"""Public city counts."""

from fastapi import APIRouter, Depends

from app.api.deps import AuthDep, limit_public
from app.schemas.auth import CityView

router = APIRouter(prefix="/api/public", tags=["public"])


@router.get(
    "/cities", response_model=list[CityView], dependencies=[Depends(limit_public("cities", 300))]
)
async def cities(service: AuthDep) -> list[CityView]:
    return [
        CityView.model_validate({"city": city, "restaurant_count": count})
        for city, count in await service.cities()
    ]
