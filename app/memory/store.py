"""Mongo-backed scoped memory. MongoDB is authoritative; Redis is only an optional cache."""
from datetime import datetime, timezone

class MemoryStore:
    def __init__(self, db):
        self.db = db

    async def remember(self, scope: str, scope_id: str, subject: str, value: str,
                       category: str = "preference", confidence: float = 1.0,
                       source_user_id: int | None = None) -> None:
        now = datetime.now(timezone.utc)
        await self.db.memories.update_one(
            {"scope": scope, "scope_id": scope_id, "subject": subject},
            {"$set": {"value": value, "category": category, "confidence": confidence,
                      "source_user_id": source_user_id, "updated_at": now},
             "$setOnInsert": {"created_at": now}},
            upsert=True,
        )

    async def recall(self, scope: str, scope_id: str, limit: int = 30) -> list[dict]:
        cursor = self.db.memories.find({"scope": scope, "scope_id": scope_id}).sort("updated_at", -1).limit(limit)
        return await cursor.to_list(length=limit)

    async def forget(self, scope: str, scope_id: str, subject: str) -> bool:
        result = await self.db.memories.delete_one(
            {"scope": scope, "scope_id": scope_id, "subject": subject}
        )
        return result.deleted_count > 0

    async def remember_person(self, group_id: str, telegram_user_id: int, display_name: str,
                              preferred_name: str | None = None, style: str | None = None) -> None:
        now = datetime.now(timezone.utc)
        await self.db.people.update_one(
            {"group_id": group_id, "telegram_user_id": telegram_user_id},
            {"$set": {"display_name": display_name, "updated_at": now,
                      **({"preferred_name": preferred_name} if preferred_name else {}),
                      **({"style": style} if style else {})},
             "$setOnInsert": {"created_at": now}},
            upsert=True,
        )

    async def get_person(self, group_id: str, telegram_user_id: int) -> dict | None:
        return await self.db.people.find_one(
            {"group_id": group_id, "telegram_user_id": telegram_user_id}
        )
