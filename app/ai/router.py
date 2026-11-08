"""Provider router with atomic quota reservation, cache-first flow and provider fallback."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging

import httpx

log = logging.getLogger("kaveri.ai")


class ProviderRouter:
    def __init__(self, settings, guardian, cache=None):
        self.settings = settings
        self.guardian = guardian
        self.cache = cache
        self.semaphore = asyncio.Semaphore(max(1, settings.max_concurrent_ai_requests))
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=7.0))

    def configured(self) -> list[tuple[str, str, str, dict]]:
        providers = []
        if self.settings.groq_api_key:
            providers.append(("groq", "https://api.groq.com/openai/v1/chat/completions",
                              self.settings.groq_api_key, {"model": "llama-3.3-70b-versatile"}))
        if self.settings.gemini_api_key:
            providers.append(("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                              self.settings.gemini_api_key, {"model": "gemini-2.5-flash"}))
        if self.settings.openrouter_api_key:
            providers.append(("openrouter", "https://openrouter.ai/api/v1/chat/completions",
                              self.settings.openrouter_api_key, {"model": "openrouter/auto"}))
        return providers

    @staticmethod
    def _cache_key(messages: list[dict], max_tokens: int) -> str:
        payload = json.dumps(
            {"messages": messages, "max_tokens": max_tokens},
            ensure_ascii=False, sort_keys=True,
        ).encode("utf-8")
        return "kaveri:ai:" + hashlib.sha256(payload).hexdigest()

    async def _cached(self, key: str) -> str | None:
        if self.cache is None:
            return None
        try:
            value = await self.cache.get(key)
            if value:
                log.info("AI response served from Redis cache.")
                return value
        except Exception as exc:
            log.warning("AI cache read failed (%s); bypassing cache.", type(exc).__name__)
        return None

    async def chat(self, messages: list[dict], max_tokens: int = 100) -> str | None:
        providers = self.configured()
        if not providers:
            log.error("No AI provider API keys configured.")
            return None

        cache_key = self._cache_key(messages, max_tokens)
        cached = await self._cached(cache_key)
        if cached:
            return cached

        # Bound concurrent calls and recheck cache after waiting: identical messages
        # queued together should not each spend quota after the first one fills cache.
        async with self.semaphore:
            cached = await self._cached(cache_key)
            if cached:
                return cached

            available = []
            for provider in providers:
                if await self.guardian.provider_available(provider[0]):
                    available.append(provider)
                else:
                    log.info("Skipping provider=%s because it is in cooldown.", provider[0])
            if not available:
                log.warning("No configured AI providers available; all are cooling down.")
                return None

            # More conservative than chars/4, especially for multilingual prompts.
            input_text = "".join(str(m.get("content", "")) for m in messages)
            char_estimate = (len(input_text) + 2) // 3
            byte_estimate = (len(input_text.encode("utf-8")) + 5) // 6
            estimate = min(8000, max(1, char_estimate, byte_estimate) + max_tokens)
            if not await self.guardian.reserve(estimate):
                usage = await self.guardian.usage()
                log.warning(
                    "AI request blocked by internal quota: estimated_tokens=%s "
                    "used=%s/%s usable=%s remaining=%s requests=%s/%s.",
                    estimate, usage["tokens"], usage["token_limit"],
                    usage["usable_tokens"], usage["remaining_tokens"],
                    usage["requests"], usage["usable_requests"],
                )
                return None

            attempted = 0
            for name, url, key, defaults in available:
                attempted += 1
                payload = {**defaults, "messages": messages, "max_tokens": max_tokens,
                           "temperature": 0.85}
                try:
                    response = await self.client.post(
                        url, json=payload,
                        headers={"Authorization": f"Bearer {key}",
                                 "Content-Type": "application/json"},
                    )
                    if response.status_code == 429:
                        log.warning("Provider=%s returned HTTP 429 (rate/quota limit).", name)
                        await self.guardian.set_provider_cooldown(
                            name, self.settings.provider_rate_limit_cooldown, "provider_rate_limit"
                        )
                        continue
                    if response.status_code in (401, 403):
                        log.error("Provider=%s rejected credentials/permission: HTTP %s.",
                                  name, response.status_code)
                        await self.guardian.set_provider_cooldown(name, 3600, "invalid_or_forbidden_key")
                        continue
                    if response.is_error:
                        detail = " ".join(response.text.split())[:300]
                        log.error("Provider=%s returned HTTP %s: %s", name, response.status_code, detail)
                        await self.guardian.set_provider_cooldown(
                            name, self.settings.provider_error_cooldown, f"http_{response.status_code}"
                        )
                        continue

                    data = response.json()
                    answer = data["choices"][0]["message"]["content"]
                    if isinstance(answer, list):
                        answer = "".join(part.get("text", "") for part in answer
                                         if isinstance(part, dict))
                    if isinstance(answer, str) and answer.strip():
                        answer = answer.strip()
                        log.info("AI response received from provider=%s.", name)
                        if self.cache is not None:
                            try:
                                await self.cache.set(cache_key, answer, ex=300)
                            except Exception as exc:
                                log.warning("AI cache write failed (%s).", type(exc).__name__)
                        return answer
                    log.warning("Provider=%s returned an empty/non-text response.", name)
                    await self.guardian.set_provider_cooldown(
                        name, self.settings.provider_error_cooldown, "empty_response"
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

            log.error("All %s available AI provider(s) failed.", attempted)
            return None

    async def close(self):
        await self.client.aclose()
