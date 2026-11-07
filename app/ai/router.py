"""Provider router with safe diagnostics and Groq/Gemini/OpenRouter fallback."""
from __future__ import annotations

import logging
import httpx

log = logging.getLogger("kaveri.ai")


class ProviderRouter:
    def __init__(self, settings, guardian):
        self.settings = settings
        self.guardian = guardian
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(25.0, connect=7.0)
        )

    def configured(self) -> list[tuple[str, str, str, dict]]:
        providers = []
        if self.settings.groq_api_key:
            providers.append((
                "groq",
                "https://api.groq.com/openai/v1/chat/completions",
                self.settings.groq_api_key,
                {"model": "llama-3.3-70b-versatile"},
            ))
        if self.settings.gemini_api_key:
            providers.append((
                "gemini",
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                self.settings.gemini_api_key,
                {"model": "gemini-2.5-flash"},
            ))
        if self.settings.openrouter_api_key:
            providers.append((
                "openrouter",
                "https://openrouter.ai/api/v1/chat/completions",
                self.settings.openrouter_api_key,
                {"model": "openrouter/auto"},
            ))
        return providers

    async def chat(self, messages: list[dict], max_tokens: int = 180) -> str | None:
        providers = self.configured()
        if not providers:
            log.error("No AI provider API keys configured.")
            return None

        estimate = min(
            5000,
            sum(len(str(m.get("content", ""))) for m in messages) // 3 + max_tokens,
        )
        if not await self.guardian.reserve(estimate):
            log.warning("AI request blocked by internal quota. estimated_tokens=%s", estimate)
            return None

        attempted = 0
        for name, url, key, defaults in providers:
            if not await self.guardian.provider_available(name):
                log.info("Skipping provider=%s because it is in cooldown.", name)
                continue
            attempted += 1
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
                    log.warning("Provider=%s returned HTTP 429 (rate/quota limit).", name)
                    await self.guardian.set_provider_cooldown(
                        name, self.settings.provider_rate_limit_cooldown,
                        "provider_rate_limit",
                    )
                    continue
                if response.status_code in (401, 403):
                    log.error("Provider=%s rejected credentials/permission: HTTP %s.", name, response.status_code)
                    await self.guardian.set_provider_cooldown(
                        name, 3600, "invalid_or_forbidden_key"
                    )
                    continue
                if response.is_error:
                    # Provider error bodies can contain account/model diagnostics; never log request headers or keys.
                    detail = " ".join(response.text.split())[:500]
                    log.error("Provider=%s returned HTTP %s: %s", name, response.status_code, detail)
                    await self.guardian.set_provider_cooldown(
                        name, self.settings.provider_error_cooldown,
                        f"http_{response.status_code}",
                    )
                    continue

                data = response.json()
                answer = data["choices"][0]["message"]["content"]
                if isinstance(answer, list):
                    answer = "".join(
                        part.get("text", "") for part in answer
                        if isinstance(part, dict)
                    )
                if isinstance(answer, str) and answer.strip():
                    log.info("AI response received from provider=%s.", name)
                    return answer.strip()
                log.warning("Provider=%s returned an empty/non-text response.", name)
                await self.guardian.set_provider_cooldown(
                    name, self.settings.provider_error_cooldown,
                    "empty_response",
                )
            except httpx.TimeoutException:
                log.warning("Provider=%s timed out.", name)
                await self.guardian.set_provider_cooldown(
                    name, self.settings.provider_error_cooldown, "timeout"
                )
            except httpx.HTTPError as exc:
                log.warning("Provider=%s network error: %s", name, type(exc).__name__)
                await self.guardian.set_provider_cooldown(
                    name, self.settings.provider_error_cooldown, "network_error"
                )
            except (KeyError, IndexError, TypeError, ValueError):
                log.exception("Provider=%s returned an invalid response payload.", name)
                await self.guardian.set_provider_cooldown(
                    name, self.settings.provider_error_cooldown, "invalid_response"
                )

        if attempted == 0:
            log.warning("No configured AI providers available; all are cooling down.")
        else:
            log.error("All %s attempted AI provider(s) failed; see provider diagnostics above.", attempted)
        return None

    async def close(self):
        await self.client.aclose()
