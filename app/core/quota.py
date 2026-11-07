"""Persistent internal quota guard. This never pretends to reset a vendor's real quota."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

def current_window(now: datetime | None = None) -> tuple[str, datetime, datetime]:
    now = (now or datetime.now(IST)).astimezone(IST)
    boundary_hour = 13 if now.hour >= 13 else 1
    start = now.replace(hour=boundary_hour, minute=0, second=0, microsecond=0)
    if now.hour < 1:
        start = start - timedelta(days=1)
    end = start + timedelta(hours=12)
    return start.strftime("%Y-%m-%dT%H:%M:%S%z"), start, end

class QuotaGuardian:
    def __init__(self, db, request_limit: int, token_limit: int, reserve_percent: int = 15):
        self.db = db
        self.request_limit = max(1, request_limit)
        self.token_limit = max(1, token_limit)
        self.reserve_percent = min(50, max(0, reserve_percent))

    async def reserve(self, estimated_tokens: int = 1) -> bool:
        key, start, end = current_window()
        usable_requests = max(1, int(self.request_limit * (100 - self.reserve_percent) / 100))
        usable_tokens = max(1, int(self.token_limit * (100 - self.reserve_percent) / 100))
        doc = await self.db.quota_windows.find_one({"_id": key})
        requests = int((doc or {}).get("requests", 0))
        tokens = int((doc or {}).get("tokens", 0))
        if requests + 1 > usable_requests or tokens + max(1, estimated_tokens) > usable_tokens:
            return False
        result = await self.db.quota_windows.update_one(
            {"_id": key, "requests": requests, "tokens": tokens},
            {"$inc": {"requests": 1, "tokens": max(1, estimated_tokens)},
             "$setOnInsert": {"starts_at": start, "ends_at": end}},
            upsert=(doc is None),
        )
        return result.modified_count == 1 or result.upserted_id is not None

    async def usage(self) -> dict:
        key, start, end = current_window()
        doc = await self.db.quota_windows.find_one({"_id": key}) or {}
        return {"window": key, "starts_at": start.isoformat(), "ends_at": end.isoformat(),
                "requests": int(doc.get("requests", 0)), "tokens": int(doc.get("tokens", 0)),
                "request_limit": self.request_limit, "token_limit": self.token_limit,
                "reserve_percent": self.reserve_percent}

    async def provider_available(self, provider: str) -> bool:
        doc = await self.db.provider_state.find_one({"_id": provider}) or {}
        until = doc.get("cooldown_until")
        if not until:
            return True
        if until.tzinfo is None:
            until = until.replace(tzinfo=ZoneInfo("UTC"))
        return datetime.now(ZoneInfo("UTC")) >= until

    async def set_provider_cooldown(self, provider: str, seconds: int, reason: str) -> None:
        until = datetime.now(ZoneInfo("UTC")) + timedelta(seconds=max(1, seconds))
        await self.db.provider_state.update_one(
            {"_id": provider},
            {"$set": {"cooldown_until": until, "reason": reason, "updated_at": datetime.now(ZoneInfo("UTC"))}},
            upsert=True,
        )
