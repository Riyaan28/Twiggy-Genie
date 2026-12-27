"""Provider-neutral text and structured completion boundaries."""

from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode


class LlmClient(Protocol):
    async def complete(self, messages: list[dict[str, str]], *, structured: bool) -> str: ...


@dataclass(frozen=True)
class Provider:
    name: str
    url: str
    key: str
    model: str


class LlmRouter:
    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.client = client
        self.timeout = min(settings.llm_timeout, 10)
        configured = {
            "gemini": Provider(
                "gemini",
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                settings.gemini_api_key,
                settings.llm_model_gemini,
            ),
            "groq": Provider(
                "groq",
                "https://api.groq.com/openai/v1/chat/completions",
                settings.groq_api_key,
                settings.llm_model_groq,
            ),
            "openrouter": Provider(
                "openrouter",
                "https://openrouter.ai/api/v1/chat/completions",
                settings.openrouter_api_key,
                settings.llm_model_openrouter,
            ),
        }
        self.providers = [
            configured[name]
            for name in dict.fromkeys(settings.llm_provider_list)
            if name in configured and configured[name].key and configured[name].model
        ]

    async def complete(self, messages: list[dict[str, str]], *, structured: bool) -> str:
        for provider in self.providers:
            payload: dict[str, Any] = {
                "model": provider.model,
                "messages": messages,
                "temperature": 0.0 if structured else 0.6,
            }
            if structured:
                payload["response_format"] = {"type": "json_object"}
            try:
                response = await self.client.post(
                    provider.url,
                    json=payload,
                    timeout=self.timeout,
                    headers={"Authorization": "Bearer " + provider.key},
                )
                response.raise_for_status()
                value = response.json()["choices"][0]["message"]["content"]
                if isinstance(value, str) and value.strip():
                    return value
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                continue
        raise AppError(ErrorCode.LLM_UNAVAILABLE)
