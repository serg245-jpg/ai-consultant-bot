"""
Общее ядро диалога с AI: сборка контекста, вызов модели и запись в историю.

Модуль НЕ зависит от Telegram — поэтому его используют и бот (handlers.py),
и альтернативные интерфейсы: консольный чат (console_chat.py) и веб-чат
(web_chat.py). Здесь минимальный путь «вопрос -> ответ»; бот добавляет к нему
пересылку менеджеру, когда AI недоступен.
"""

from __future__ import annotations

import ai
import prompts
import storage
from config import settings


async def reply(client_id: int, message: str) -> ai.AIResult:
    """
    Отвечает на сообщение с учётом истории диалога.

    client_id — идентификатор собеседника (в консоли фиксированный, в веб-чате
    получается из идентификатора сессии). Бросает ai.AIError, если модель
    недоступна — решение, что показать пользователю, остаётся за вызывающим кодом.
    """
    storage.add_message(
        client_id=client_id,
        role=storage.ROLE_USER,
        content=message,
        tokens_in=ai.estimate_tokens(message),
    )

    messages = [{"role": storage.ROLE_SYSTEM, "content": prompts.build_system_prompt()}]
    messages += storage.history(client_id, settings.ai_history_limit)

    result = await ai.ask(messages)

    storage.add_message(
        client_id=client_id,
        role=storage.ROLE_ASSISTANT,
        content=result.text,
        tokens_in=result.prompt_tokens,
        tokens_out=result.completion_tokens,
    )
    return result
