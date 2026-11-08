# KAVERI

KAVERI is a fictional, Malayalam/Manglish-first Telegram group character designed for natural, context-aware conversation.

## Core design
- Group-only Telegram bot (Aiogram 3, long polling).
- Fictional character profile kept consistent across providers.
- Per-user, per-group and character-level persistent memory in MongoDB.
- Redis for cache, short-lived locks and rate-limit acceleration only.
- Quota Guardian: request/token budgets, provider cooldowns, circuit breakers, duplicate suppression, caching and two internal budget windows (01:00 and 13:00 Asia/Kolkata).
- Provider adapters are isolated so providers can be added or removed without changing memory/personality logic.
- Conservative group participation: respond to mentions, replies and direct questions; occasional opt-in participation only.
- Privacy-aware memory: explicit remember/forget controls and no indiscriminate storage of casual chat.

## Important quota note
The 01:00/13:00 IST resets apply only to KAVERI's internal budget windows. They do **not** reset a provider's actual quota or billing limits. Provider-specific reset/cooldown state must be respected. Never retry a quota-exhausted provider until its real reset time or a safe configured cooldown.

## Railway deployment
1. Create a Railway project from this GitHub repository.
2. Add a MongoDB service and provide its connection string as `MONGO_URL`.
3. Optionally add Redis and set `REDIS_URL`. MongoDB remains the source of truth.
4. Set `BOT_TOKEN` and at least one supported AI provider key.
5. Deploy using the included Dockerfile.

See `.env.example` for configuration. Never commit secrets.

## Contextual Telegram sticker pack

Set `STICKER_PACK_NAME` to the short name from a public Telegram sticker-pack link:
`https://t.me/addstickers/YourPackShortName`.

KAVERI loads the pack through Telegram's Bot API at startup and uses each sticker's associated emoji to select a matching sticker for recognizable moods (happy, sad, angry, affectionate, surprised or sleepy). It avoids repeating the last three stickers where alternatives exist and skips stickers for neutral messages. Set `STICKER_MODE=contextual`. The older `STICKER_FILE_IDS` setting remains available as a fallback when no pack could be loaded.

The sticker pack must be accessible through Telegram's Bot API. Sticker pack loading is independent of MongoDB memories and quota-window records; it does not reset or modify either.

## Initial status
This repository starts with the deployment foundation and core architecture. Provider integrations, complete admin commands, richer voice/sticker features and production test coverage are staged for implementation; do not assume a feature is complete just because it is listed in the roadmap.

## Character transparency
KAVERI is a fictional persona, not a real person. It should speak casually and naturally without claiming to be a human. Character details are used consistently when relevant and should not be volunteered unnecessarily.
