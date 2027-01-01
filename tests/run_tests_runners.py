r"""
Автотесты запусков БЕЗ Telegram: консольного и веб-чата.

Проверяют, что AI-ядро переиспользуется без aiogram: веб-сервер (aiohttp)
и общее ядро chat_core работают с той же моделью и той же историей.
Модель подменяется заглушкой — сеть и ключ API не нужны.

Запуск из корня проекта:
    .\.venv\Scripts\python.exe tests\run_tests_runners.py
"""

from __future__ import annotations

import asyncio
import inspect
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

os.environ.update(
    {
        "COMPANY_NAME": "Студия «Тест»",
        "DEEPSEEK_API_KEY": "test-key",
        "AI_MODEL": "deepseek-chat",
        "AI_HISTORY_LIMIT": "8",
    }
)

from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import ai          # noqa: E402
import chat_core   # noqa: E402
import console_chat  # noqa: E402
import storage     # noqa: E402
import web_chat    # noqa: E402

storage.DB_PATH = BASE_DIR / "tests" / "test_runners.db"
storage.DB_PATH.unlink(missing_ok=True)

AI_REPLY = "Бот приёма заявок — от 30 000 ₽, срок 3–5 дней."
PROBLEMS: list[str] = []


def check(condition: bool, label: str) -> None:
    if condition:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}")
        PROBLEMS.append(label)


def section(title: str) -> None:
    print("")
    print(f"=== {title} ===")


async def main() -> None:
    storage.init_db()

    async def fake_ask(messages):
        return ai.AIResult(
            text=AI_REPLY, prompt_tokens=120, completion_tokens=30, model="deepseek-chat"
        )

    async def failing_ask(messages):
        raise ai.AIError("нет связи")

    ai.ask = fake_ask                     # type: ignore[assignment]
    ai.is_configured = lambda: True       # type: ignore[assignment]

    # ------------------------------------------------------------------ 1 ----
    section("1. Идентификатор сессии для истории")
    same_a = web_chat.session_to_id("abc")
    same_b = web_chat.session_to_id("abc")
    other = web_chat.session_to_id("xyz")
    check(isinstance(same_a, int) and same_a == same_b, "id сессии стабилен для одной строки")
    check(same_a != other, "разные сессии получают разные id")

    # ------------------------------------------------------------------ 2 ----
    section("2. Общее ядро диалога (chat_core)")
    result = await chat_core.reply(555, "Сколько стоит бот?")
    check(isinstance(result, ai.AIResult) and result.text == AI_REPLY,
          "chat_core.reply возвращает ответ модели")
    check([m["role"] for m in storage.history(555, 10)] == ["user", "assistant"],
          "вопрос и ответ записаны в историю")

    # ------------------------------------------------------------------ 3 ----
    section("3. Веб-чат (aiohttp): страница и API")
    client = TestClient(TestServer(web_chat.build_app()))
    await client.start_server()
    try:
        resp = await client.get("/")
        body = await resp.text()
        check(resp.status == 200 and "text/html" in resp.headers["Content-Type"],
              "GET / отдаёт HTML-страницу")
        check("AI-консультант" in body and "/api/chat" in body, "на странице есть чат и вызов API")

        resp = await client.get("/health")
        data = await resp.json()
        check(resp.status == 200 and data.get("ai") is True and data.get("model") == "deepseek-chat",
              "GET /health: сервер жив, AI включён")

        resp = await client.post("/api/chat", json={"message": "Привет", "session_id": "s1"})
        data = await resp.json()
        check(resp.status == 200 and data.get("reply") == AI_REPLY, "POST /api/chat возвращает ответ AI")
        check(data.get("tokens") == 150 and data.get("cost_usd", 0) > 0,
              "в ответе есть токены и оценка стоимости")

        sid = web_chat.session_to_id("s1")
        check([m["role"] for m in storage.history(sid, 10)] == ["user", "assistant"],
              "история веб-сессии сохраняется в базу")

        resp = await client.post("/api/chat", json={"message": "   ", "session_id": "s1"})
        check(resp.status == 400, "пустое сообщение -> 400")

        resp = await client.post("/api/chat", data="не json",
                                 headers={"Content-Type": "text/plain"})
        check(resp.status == 400, "не-JSON тело -> 400")

        ai.is_configured = lambda: False   # type: ignore[assignment]
        resp = await client.post("/api/chat", json={"message": "тест", "session_id": "s1"})
        check(resp.status == 503, "без ключа AI -> 503 с понятной ошибкой")
        ai.is_configured = lambda: True    # type: ignore[assignment]

        ai.ask = failing_ask               # type: ignore[assignment]
        resp = await client.post("/api/chat", json={"message": "тест", "session_id": "s1"})
        check(resp.status == 502, "сбой модели -> 502")
        ai.ask = fake_ask                  # type: ignore[assignment]

        resp = await client.post("/api/reset", json={"session_id": "s1"})
        check(resp.status == 200 and storage.history(sid, 10) == [],
              "POST /api/reset очищает историю сессии")
    finally:
        await client.close()

    # ------------------------------------------------------------------ 4 ----
    section("4. Консольный режим")
    check(isinstance(console_chat.USER_ID, int), "у консоли есть фиксированный id собеседника")
    check(inspect.iscoroutinefunction(console_chat.main),
          "console_chat.main — корутина (запускается через asyncio.run)")
    check(console_chat.chat_core is chat_core, "консоль использует то же ядро chat_core")

    # ------------------------------------------------------------------ 5 ----
    section("5. Итоги")
    try:
        storage.connection().close()
    except Exception:
        pass
    storage.DB_PATH.unlink(missing_ok=True)
    await ai.close()

    print("")
    if PROBLEMS:
        print(f"ПРОБЛЕМЫ ({len(PROBLEMS)}):")
        for problem in PROBLEMS:
            print(f"  - {problem}")
        raise SystemExit(1)
    print("ВСЕ ТЕСТЫ ПРОЙДЕНЫ")


if __name__ == "__main__":
    asyncio.run(main())
