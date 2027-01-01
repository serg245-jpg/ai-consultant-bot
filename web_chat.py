r"""
Локальный веб-чат с AI-консультантом — БЕЗ Telegram.

Поднимает маленький сервер на aiohttp (уже в зависимостях) и отдаёт страницу
чата: браузер шлёт сообщения на POST /api/chat, сервер отвечает через модель.
Telegram-токен не нужен — достаточно ключа DeepSeek в .env.

Запуск:
    .\.venv\Scripts\python.exe web_chat.py            # http://127.0.0.1:8080
    .\.venv\Scripts\python.exe web_chat.py 9000       # другой порт
    .\.venv\Scripts\python.exe web_chat.py 9000 0.0.0.0   # доступ из сети

Маршруты:
    GET  /            — страница чата
    POST /api/chat    — {"message": "...", "session_id": "..."} -> {"reply", "tokens", "cost_usd"}
    POST /api/reset   — {"session_id": "..."} -> очистить историю диалога
    GET  /health      — статус сервера и AI
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import sys
from pathlib import Path

from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai          # noqa: E402
import chat_core   # noqa: E402
import storage     # noqa: E402
from config import settings  # noqa: E402
from web_page import PAGE    # noqa: E402

logger = logging.getLogger("web_chat")

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8080
MAX_MESSAGE_LEN = 1000


def session_to_id(session_id: str) -> int:
    """Стабильный целочисленный id «клиента» из строки сессии (для истории в базе)."""
    digest = hashlib.sha256(session_id.encode("utf-8")).digest()[:6]
    return int.from_bytes(digest, "big")


def build_app() -> web.Application:
    """Собирает aiohttp-приложение (удобно и для автотестов)."""
    app = web.Application()

    async def index(request: web.Request) -> web.Response:
        return web.Response(text=PAGE, content_type="text/html")

    async def health(request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": True,
                "ai": ai.is_configured(),
                "demo": ai.is_demo(),
                "model": settings.ai_model,
            }
        )

    async def chat(request: web.Request) -> web.Response:
        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"error": "Ожидается JSON"}, status=400)
        if not isinstance(payload, dict):
            return web.json_response({"error": "Неверный формат данных"}, status=400)

        message = str(payload.get("message") or "").strip()[:MAX_MESSAGE_LEN]
        session_id = str(payload.get("session_id") or "default")[:64]
        if not message:
            return web.json_response({"error": "Пустое сообщение"}, status=400)
        if not ai.is_configured():
            return web.json_response(
                {"error": "AI не настроен: задайте DEEPSEEK_API_KEY в .env"}, status=503
            )

        try:
            result = await chat_core.reply(session_to_id(session_id), message)
        except ai.AIError as error:
            logger.warning("AI недоступен: %s", error)
            return web.json_response({"error": f"AI недоступен: {error}"}, status=502)

        return web.json_response(
            {
                "reply": result.text,
                "tokens": result.total_tokens,
                "cost_usd": round(result.cost_usd, 6),
            }
        )

    async def reset(request: web.Request) -> web.Response:
        try:
            payload = await request.json()
        except Exception:
            payload = {}
        session_id = str((payload or {}).get("session_id") or "default")[:64]
        storage.clear_history(session_to_id(session_id))
        return web.json_response({"ok": True})

    app.router.add_get("/", index)
    app.router.add_get("/health", health)
    app.router.add_post("/api/chat", chat)
    app.router.add_post("/api/reset", reset)
    return app


async def main(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    storage.init_db()
    runner = web.AppRunner(build_app())
    await runner.setup()
    await web.TCPSite(runner, host, port).start()

    if ai.is_demo():
        status = "демо-режим (без модели)"
    elif ai.is_configured():
        status = f"включён · {settings.ai_model}"
    else:
        status = "выключен (нет DEEPSEEK_API_KEY)"
    print(f"Веб-чат AI-консультанта: http://{host}:{port}")
    print(f"AI: {status}. Ctrl+C — остановить.")

    try:
        while True:
            await asyncio.sleep(3600)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        await runner.cleanup()
        await ai.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    args = sys.argv[1:]
    port = int(args[0]) if args and args[0].isdigit() else DEFAULT_PORT
    host = args[1] if len(args) > 1 else DEFAULT_HOST
    try:
        asyncio.run(main(host, port))
    except (KeyboardInterrupt, SystemExit):
        pass
