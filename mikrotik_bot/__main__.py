import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from dotenv import load_dotenv

from .config import load_devices, load_settings
from .handlers import build_router
from .ratelimit import UserRateLimiter
from .service import DeviceService

log = logging.getLogger("mikrotik_bot")


async def run() -> None:
    settings = load_settings()
    handlers = [logging.StreamHandler(sys.stdout)]
    if settings.log_file:
        handlers.append(logging.FileHandler(settings.log_file, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # aiogram logs request URLs at INFO in some versions; those contain the bot token.
    logging.getLogger("aiogram").setLevel(logging.WARNING)

    devices = load_devices(settings.devices_file)
    if not settings.allowed_user_ids:
        log.warning("ALLOWED_USER_IDS is empty: the bot will refuse everyone. "
                    "Send /myid to it and put your id in .env.")

    service = DeviceService(devices, settings.cache_ttl, settings.failure_cache_ttl)
    limiter = UserRateLimiter(settings.user_requests_per_minute)

    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router(service, limiter, settings.allowed_user_ids))

    if settings.notify_chat_id:
        try:
            await bot.send_message(settings.notify_chat_id,
                                   f"Бот запущен, роутеров: {len(devices)}. Команды: /help")
        except Exception as exc:
            log.error("Could not send the start-up message (%s)", type(exc).__name__)

    log.info("Started with %d devices, %d allowed users", len(devices), len(settings.allowed_user_ids))
    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


def main() -> None:
    load_dotenv()
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        log.info("Stopped")


if __name__ == "__main__":
    main()
