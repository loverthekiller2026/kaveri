"""Provider router with Groq, Gemini and OpenRouter fallback."""
from __future__ import annotations

import httpx


class ProviderRouter:
    def __init__(self, settings, guardian):
        self.settings = settings
        self.guardian = guardian
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(25.0, connect=7.0)
        )

    def configured(self) -> list[tuple[str, str, str, dict, str]]:
        providers = []
        if self.settings.groq_api_key:
            providers.append((
                "groq",
                "https://api.groq.com/openai/v1/chat/completions",
                self.settings.groq_api_key,
                {"model": "llama-3.3-70b-versatile"},
                "bearer",
            ))
        if self.settings.gemini_api_key:
            providers.append((
                "gemini",
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                self.settings.gemini_api_key,
                {"model": "gemini-2.5-flash"},
                "bearer",
            ))
        if self.settings.openrouter_api_key:
            providers.append((
                "openrouter",
                "https://openrouter.ai/api/v1/chat/completions",
                self.settings.openrouter_api_key,
                {"model": "openrouter/auto"},
                "bearer",
            ))
        return providers

    async def chat(self, messages: list[dict], max_tokens: int = 180) -> str | None:
        providers = self.configured()
        if not providers:
            return None

        estimate = min(
            5000,
            sum(len(str(m.get("content", ""))) for m in messages) // 3 + max_tokens,
        )
        if not await self.guardian.reserve(estimate):
            return None

        for name, url, key, defaults, auth_mode in providers:
            if not await self.guardian.provider_available(name):
                continue
            payload = {
                **defaults,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": 0.85,
            }
            try:
                response = await self.client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {key}",
                        "Content-Type": "application/json",
                    },
                )
                if response.status_code == 429:
                    await self.guardian.set_provider_cooldown(
                        name, self.settings.provider_rate_limit_cooldown,
                        "provider_rate_limit",
                    )
                    continue
                if response.status_code in (401, 403):
                    await self.guardian.set_provider_cooldown(
                        name, 3600, "invalid_or_forbidden_key"
                    )
                    continue
                response.raise_for_status()
                data = response.json()
                answer = data["choices"][0]["message"]["content"]
                if isinstance(answer, list):
                    answer = "".join(
                        part.get("text", "") for part in answer
                        if isinstance(part, dict)
                    )
                if isinstance(answer, str) and answer.strip():
                    return answer.strip()
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
                await self.guardian.set_provider_cooldown(
                    name, self.settings.provider_error_cooldown,
                    "temporary_provider_error",
                )
        return None

    async def close(self):
        await self.client.aclose()
