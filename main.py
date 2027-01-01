"""
Точка входа: логирование, создание бота, подключение роутеров, long polling.

Запуск: python main.py   (перед запуском заполните .env — см. .env.example)
"""

from __future__ import annotations

import asyncio
import html
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent

import admin_handlers
import ai
import storage
from config import settings
from handlers import router as client_router

logger = logging.getLogger(__name__)
LOG_PATH = Path(__file__).resolve().parent / "bot.log"

# Пауза перед повторным запуском опроса после обрыва сети
POLLING_RESTART_DELAY = 10


def setup_logging() -> None:
    """Логи пишем и в консоль, и в bot.log (с ротацией файла)."""
    formatter = logging.Formatter("%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")

    root = logging.getLogger()
    root.setLevel(logging.INFO)

    console = logging.StreamHandler()
    console.setFormatter(formatter)
    root.addHandler(console)

    file_handler = RotatingFileHandler(
        LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)


def register_error_handler(dispatcher: Dispatcher) -> None:
    """Глобальный обработчик ошибок: пишем в лог и предупреждаем администраторов."""

    @dispatcher.errors()
    async def on_error(event: ErrorEvent) -> bool:
        logger.exception("Необработанная ошибка: %s", event.exception)
        text = (
            "⚠️ <b>Ошибка в боте</b>\n"
            f"Обновление: <code>id={event.update.update_id}</code>\n"
            f"Тип: <code>{html.escape(type(event.exception).__name__)}</code>\n"
            "Подробности в файле bot.log"
        )
        for admin_id in settings.admin_ids:
            try:
                await event.update.bot.send_message(chat_id=admin_id, text=text)
            except TelegramAPIError:
                logger.warning("Не удалось уведомить администратора %s", admin_id)
        return True


async def main() -> None:
    """Собирает бота, базу и роутеры, затем запускает опрос Telegram."""
    setup_logging()

    # Telegram-боту нужны токен и хотя бы один администратор.
    # Консольный и веб-режимы (console_chat.py / web_chat.py) работают без них.
    if not settings.bot_token:
        raise RuntimeError(
            "Не задан BOT_TOKEN. Скопируйте .env.example в .env и заполните значения "
            "(или запустите console_chat.py / web_chat.py — им токен не нужен)."
        )
    if not settings.admin_ids:
        raise RuntimeError(
            "Не задан ADMIN_IDS. Укажите свой Telegram ID в .env "
            "(подсказка: setup_admin.py)."
        )

    storage.init_db()
    logger.info("База диалогов готова: %s", storage.DB_PATH)
    logger.info(
        "AI: %s (модель %s)",
        "демо-режим (без модели)" if ai.is_demo()
        else ("включён" if ai.is_configured() else "выключен (нет DEEPSEEK_API_KEY)"),
        settings.ai_model,
    )

    # Прокси нужен, если провайдер или VPN рвут соединение с api.telegram.org:
    # в .env задайте TELEGRAM_PROXY=http://127.0.0.1:ПОРТ
    session = AiohttpSession(proxy=settings.telegram_proxy) if settings.telegram_proxy else None
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        session=session,
    )
    if settings.telegram_proxy:
        logger.info("Запросы к Telegram идут через прокси %s", settings.telegram_proxy)
    dispatcher = Dispatcher(storage=MemoryStorage())

    # Важен порядок: сначала админский роутер, потом клиентский (в нём есть catch-all)
    dispatcher.include_router(admin_handlers.router)
    dispatcher.include_router(client_router)
    register_error_handler(dispatcher)

    # Убираем вебхук и старые обновления, чтобы не отвечать на сообщения из прошлого.
    try:
        await bot.delete_webhook(drop_pending_updates=True)
    except TelegramAPIError:
        logger.warning("Не удалось сбросить вебхук (нет связи с Telegram) — продолжаю запуск")

    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(
                chat_id=admin_id,
                text=(
                    "✅ <b>AI-бот запущен</b> и принимает вопросы.\n"
                    "Команды: /adminhelp, /stats, /leads, /export"
                ),
            )
        except TelegramAPIError:
            logger.warning(
                "Администратор %s не получил уведомление о запуске — нажмите /start у бота",
                admin_id,
            )

    logger.info(
        "Бот запущен. Администраторы: %s. Опрос: %s сек. История диалога: %s сообщений.",
        settings.admin_ids,
        settings.polling_timeout,
        settings.ai_history_limit,
    )

    # Опрос с самовосстановлением: обрыв сети (VPN, Wi-Fi, провайдер) не роняет бота.
    while True:
        try:
            await dispatcher.start_polling(bot, polling_timeout=settings.polling_timeout)
            break
        except asyncio.CancelledError:
            raise
        except TelegramAPIError as error:
            logger.warning(
                "Опрос Telegram прервался (%s) — перезапускаю через %s сек.",
                error,
                POLLING_RESTART_DELAY,
            )
            await asyncio.sleep(POLLING_RESTART_DELAY)
        except Exception:
            logger.exception(
                "Неожиданная ошибка опроса — перезапускаю через %s сек.",
                POLLING_RESTART_DELAY,
            )
            await asyncio.sleep(POLLING_RESTART_DELAY)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Бот остановлен")
