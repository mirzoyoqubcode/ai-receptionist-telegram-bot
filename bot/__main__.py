"""Run with: python -m bot"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from . import config, knowledge
from .brain import make_brain
from .handlers import router
from .storage import BookingStore


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config.load()
    kb = knowledge.load(cfg.knowledge)
    brain = make_brain(cfg.brain, kb, cfg.model, cfg.effort)
    logging.info("Knowledge: %s (%d services). Brain: %s, model %s", kb.name, len(kb.services),
                 type(brain).__name__, cfg.model)

    bot = Bot(cfg.bot_token)
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    dp["cfg"], dp["kb"], dp["brain"] = cfg, kb, brain
    dp["store"] = BookingStore(cfg.data_dir / "bookings.json")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
