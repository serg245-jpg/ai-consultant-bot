r"""
Чат с AI-консультантом в терминале — БЕЗ Telegram.

Переиспользует то же AI-ядро проекта (ai.py, prompts.py, storage.py, chat_core.py).
Telegram-токен и администраторы не нужны — достаточно ключа DeepSeek.

Запуск:
    .\.venv\Scripts\python.exe console_chat.py
Команды во время чата: /reset — очистить диалог, /exit — выход.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai          # noqa: E402
import chat_core   # noqa: E402
import storage     # noqa: E402
from config import settings  # noqa: E402

# В консоли один собеседник — фиксированный id для истории в базе
USER_ID = 1


def _print_help() -> None:
    print(
        f"AI-консультант {settings.company_name} · модель {settings.ai_model}\n"
        "Пишите вопрос и нажимайте Enter. /reset — очистить диалог, /exit — выход.\n"
    )


async def main() -> None:
    if not ai.is_configured():
        print("AI выключен: в .env не задан DEEPSEEK_API_KEY.")
        print("В консоли нет менеджера, который ответил бы вместо AI, — добавьте ключ и повторите.")
        return

    storage.init_db()
    _print_help()

    while True:
        try:
            text = input("Вы: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nПока!")
            break

        if not text:
            continue
        if text in ("/exit", "/quit"):
            print("Пока!")
            break
        if text == "/reset":
            storage.clear_history(USER_ID)
            print("Диалог очищен.\n")
            continue

        try:
            result = await chat_core.reply(USER_ID, text)
        except ai.AIError as error:
            print(f"[AI недоступен: {error}]\n")
            continue

        print(f"AI: {result.text}")
        print(f"    ({result.total_tokens} токенов, ~${result.cost_usd:.4f})\n")

    await ai.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
