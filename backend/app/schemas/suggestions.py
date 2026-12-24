from typing import Any

from pydantic import BaseModel


class SuggestionResponse(BaseModel):
    items: list[dict[str, Any]]
    context: dict[str, Any]
