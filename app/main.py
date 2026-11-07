import asyncio
import logging
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.enums import ChatType
from motor.motor_asyncio import AsyncIOMotorClient
from redis.asyncio import Redis

from app.config import settings
from app.character import CHARACTER, PERSONALITY_RULES
from app.core.quota import QuotaGuardian
from app.memory.store import MemoryStore

logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
log = logging.getLogger("kaveri")

async def main():
    mongo = AsyncIOMotorClient(settings.mongo_url, serverSelectionTimeoutMS=10000)
    db = mongo[settings.mongo_database]
    await mongo.admin.command("ping")
    await db.memories.create_index([("scope", 1), ("scope_id", 1), ("subject", 1)], unique=True)
    await db.people.create_index([("group_id", 1), ("telegram_user_id", 1)], unique=True)
    await db.quota_windows.create_index("ends_at", expireAfterSeconds=60 * 60 * 24 * 14)
    redis = None
    if settings.redis_url:
        redis = Redis.from_url(settings.redis_url, decode_responses=True)
        await redis.ping()

    bot = Bot(settings.bot_token)
    dp = Dispatcher()
    dp["db"] = db
    dp["memory"] = MemoryStore(db)
    dp["quota"] = QuotaGuardian(db, settings.quota_window_request_limit,
                                settings.quota_window_token_limit,
                                settings.quota_emergency_reserve_percent)
    dp["redis"] = redis

    @dp.message(Command("start", "help"))
    async def help_command(message: Message):
        if settings.group_only and message.chat.type == ChatType.PRIVATE:
            await message.answer("ഞാൻ ഇപ്പോൾ ഗ്രൂപ്പുകളിലാണ് സംസാരിക്കുന്നത് 😄")
            return
        await message.answer("ഹായ് 😄 ഞാൻ Kaveri. ഗ്രൂപ്പിൽ എന്നെ tag ചെയ്യുകയോ എന്റെ message-ന് reply ചെയ്യുകയോ ചെയ്യൂ.")

    @dp.message(Command("status"))
    async def status_command(message: Message):
        if settings.owner_id and message.from_user and message.from_user.id != settings.owner_id:
            return
        usage = await dp["quota"].usage()
        await message.answer(
            f"KAVERI status\nInternal window: {usage['starts_at']} – {usage['ends_at']} IST\n"
            f"Requests: {usage['requests']}/{usage['request_limit']}\n"
            f"Estimated tokens: {usage['tokens']}/{usage['token_limit']}\n"
            f"Emergency reserve: {usage['reserve_percent']}%"
        )

    @dp.message()
    async def group_guard(message: Message):
        if settings.group_only and message.chat.type == ChatType.PRIVATE:
            return
        if message.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
            return
        if message.from_user and not message.from_user.is_bot:
            await dp["memory"].remember_person(
                str(message.chat.id), message.from_user.id,
                message.from_user.full_name
            )
        # AI provider integration is intentionally not enabled in this bootstrap.
        # Only respond when explicitly addressed; avoid spending quota on every group message.
        me = await bot.get_me()
        text = message.text or message.caption or ""
        addressed = bool(message.reply_to_message and message.reply_to_message.from_user
                         and message.reply_to_message.from_user.id == me.id)
        mentioned = bool(me.username and f"@{me.username.lower()}" in text.lower())
        if addressed or mentioned:
            await message.reply("എന്താ പറയ് 😄 ഇപ്പൊ എന്റെ AI connection ഒരുക്കുന്ന ഘട്ടത്തിലാണ്.")

    try:
        log.info("KAVERI starting; fictional character=%s", CHARACTER["name"])
        await dp.start_polling(bot)
    finally:
        if redis:
            await redis.aclose()
        mongo.close()
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
