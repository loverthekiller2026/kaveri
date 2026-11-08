"""Atomic MongoDB-backed quota guard. MongoDB remains authoritative; Redis is never used for quota."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pymongo.errors import DuplicateKeyError

IST = ZoneInfo("Asia/Kolkata")


def current_window(now: datetime | None = None) -> tuple[str, datetime, datetime]:
    now = (now or datetime.now(IST)).astimezone(IST)
    boundary_hour = 13 if now.hour >= 13 else 1
    start = now.replace(hour=boundary_hour, minute=0, second=0, microsecond=0)
    if now.hour < 1:
        start -= timedelta(days=1)
    end = start + timedelta(hours=12)
    return start.strftime("%Y-%m-%dT%H:%M:%S%z"), start, end


def usable_limits(request_limit: int, token_limit: int, reserve_percent: int) -> tuple[int, int]:
    reserve = min(50, max(0, int(reserve_percent)))
    return (
        max(1, int(request_limit) * (100 - reserve) // 100),
        max(1, int(token_limit) * (100 - reserve) // 100),
    )


class QuotaGuardian:
    def __init__(self, db, request_limit: int, token_limit: int, reserve_percent: int = 15):
        self.db = db
        self.request_limit = max(1, request_limit)
        self.token_limit = max(1, token_limit)
        self.reserve_percent = min(50, max(0, reserve_percent))

    async def reserve(self, estimated_tokens: int = 1) -> bool:
        key, start, end = current_window()
        usable_requests, usable_tokens = usable_limits(
            self.request_limit, self.token_limit, self.reserve_percent
        )
        amount = max(1, int(estimated_tokens))

        # Ensure the window document exists. Concurrent first writers may race on _id.
        try:
            await self.db.quota_windows.update_one(
                {"_id": key},
                {"$setOnInsert": {
                    "requests": 0, "tokens": 0,
                    "starts_at": start, "ends_at": end,
                }},
                upsert=True,
            )
        except DuplicateKeyError:
            pass

        # A single conditional MongoDB update makes check+increment atomic.
        # This prevents simultaneous requests from reading the same old counters
        # and either overspending the budget or being incorrectly rejected.
        result = await self.db.quota_windows.update_one(
            {
                "_id": key,
                "$expr": {
                    "$and": [
                        {"$lt": [{"$ifNull": ["$requests", 0]}, usable_requests]},
                        {"$lte": [
                            {"$add": [{"$ifNull": ["$tokens", 0]}, amount]},
                            usable_tokens,
                        ]},
                    ]
                },
            },
            {"$inc": {"requests": 1, "tokens": amount}},
        )
        return result.modified_count == 1

    async def usage(self) -> dict:
        key, start, end = current_window()
        doc = await self.db.quota_windows.find_one({"_id": key}) or {}
        usable_requests, usable_tokens = usable_limits(
            self.request_limit, self.token_limit, self.reserve_percent
        )
        requests = int(doc.get("requests", 0))
        tokens = int(doc.get("tokens", 0))
        return {
            "window": key, "starts_at": start.isoformat(), "ends_at": end.isoformat(),
            "requests": requests, "tokens": tokens,
            "request_limit": self.request_limit, "token_limit": self.token_limit,
            "usable_requests": usable_requests, "usable_tokens": usable_tokens,
            "remaining_requests": max(0, usable_requests - requests),
            "remaining_tokens": max(0, usable_tokens - tokens),
            "reserve_percent": self.reserve_percent,
        }

    async def provider_available(self, provider: str) -> bool:
        doc = await self.db.provider_state.find_one({"_id": provider}) or {}
        until = doc.get("cooldown_until")
        if not until:
            return True
        if until.tzinfo is None:
            until = until.replace(tzinfo=ZoneInfo("UTC"))
        return datetime.now(ZoneInfo("UTC")) >= until

    async def set_provider_cooldown(self, provider: str, seconds: int, reason: str) -> None:
        now = datetime.now(ZoneInfo("UTC"))
        until = now + timedelta(seconds=max(1, seconds))
        await self.db.provider_state.update_one(
            {"_id": provider},
            {"$set": {"cooldown_until": until, "reason": reason, "updated_at": now}},
            upsert=True,
        )
