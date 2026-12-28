from __future__ import annotations

import asyncio
import logging

import uvicorn
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from app.api import create_app
from app.bot.handlers_admin import router as admin_router
from app.bot.handlers_user import router as user_router
from app.config import get_settings
from app.db import init_db
from app.tunnel import run_auto_tunnel

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    await init_db(settings.DB_PATH)
    logger.info("Database initialized at %s", settings.DB_PATH)

    bot = Bot(token=settings.BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp.include_router(admin_router)
    dp.include_router(user_router)

    fastapi_app = create_app(settings=settings, bot=bot)
    uv_config = uvicorn.Config(
        fastapi_app,
        host=settings.HOST,
        port=settings.PORT,
        log_level="info",
    )
    server = uvicorn.Server(uv_config)

    logger.info("Starting WebApp API on http://%s:%s and Telegram Bot polling...", settings.HOST, settings.PORT)

    tasks = [
        asyncio.create_task(server.serve()),
        asyncio.create_task(dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())),
    ]
    if settings.AUTO_TUNNEL:
        tasks.append(asyncio.create_task(run_auto_tunnel(settings)))

    done, pending = await asyncio.wait(
        tasks,
        return_when=asyncio.FIRST_COMPLETED,
    )
    for task in pending:
        task.cancel()
    await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
