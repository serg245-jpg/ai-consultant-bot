"""
Клиент DeepSeek (OpenAI-совместимый /chat/completions) для aiogram-бота.

Модуль изолирует всю работу с LLM: сборку запроса, оценку токенов и стоимости,
обработку ошибок сети и API. Обработчики обращаются к одной функции ask(),
а настройки (модель, лимиты, цены) берутся из config.settings.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import aiohttp

from config import settings

logger = logging.getLogger(__name__)


class AIError(Exception):
    """Ошибка обращения к модели (сеть, ключ, лимиты и т.п.)."""


@dataclass
class AIResult:
    """Ответ модели вместе с расходом токенов и оценкой стоимости."""

    text: str
    prompt_tokens: int
    completion_tokens: int
    model: str

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def cost_usd(self) -> float:
        """Оценка стоимости запроса по ценам из .env (USD)."""
        return (
            self.prompt_tokens / 1_000_000 * settings.ai_price_in
            + self.completion_tokens / 1_000_000 * settings.ai_price_out
        )


def estimate_tokens(text: str) -> int:
    """Грубая оценка токенов: для русского текста ≈ 3 символа на токен."""
    return max(1, len(text) // 3) if text else 0


def is_demo() -> bool:
    """Демо-режим: отвечаем по сценарию, без внешней модели (когда ключа нет)."""
    return settings.ai_demo and not settings.ai_enabled


def is_configured() -> bool:
    """Можно ли отвечать: есть ключ API или включён демо-режим."""
    return settings.ai_enabled or settings.ai_demo


class AIClient:
    """Тонкая обёртка над HTTP-API. Держит одно соединение aiohttp."""

    def __init__(self) -> None:
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()

    async def ask(self, messages: list[dict]) -> AIResult:
        """Отправляет диалог в модель и возвращает ответ. Бросает AIError."""
        if not is_configured():
            raise AIError("Не задан DEEPSEEK_API_KEY — AI выключен")

        url = settings.ai_base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": settings.ai_model,
            "messages": messages,
            "temperature": settings.ai_temperature,
            "max_tokens": settings.ai_max_tokens,
            "stream": False,
        }
        headers = {
            "Authorization": f"Bearer {settings.deepseek_api_key}",
            "Content-Type": "application/json",
        }

        session = await self._get_session()
        try:
            async with session.post(
                url,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=60),
            ) as response:
                if response.status != 200:
                    body = await response.text()
                    raise AIError(f"Модель ответила {response.status}: {body[:200]}")
                data = await response.json()
        except aiohttp.ClientError as error:
            raise AIError(f"Нет связи с моделью: {error}") from error
        except AIError:
            raise
        except Exception as error:  # неожиданный формат ответа
            raise AIError(f"Некорректный ответ модели: {error}") from error

        try:
            text = (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, TypeError) as error:
            raise AIError("В ответе модели нет текста") from error
        if not text:
            raise AIError("Модель вернула пустой ответ")

        usage = data.get("usage") or {}
        prompt_tokens = int(
            usage.get("prompt_tokens")
            or estimate_tokens(" ".join(str(message.get("content", "")) for message in messages))
        )
        completion_tokens = int(usage.get("completion_tokens") or estimate_tokens(text))
        return AIResult(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            model=data.get("model") or settings.ai_model,
        )


# --- Демо-режим (без внешней модели) ----------------------------------------

DEMO_WELCOME = (
    "Здравствуйте! Я AI-консультант (демо-режим). Подскажу по услугам, ценам "
    "и срокам, а при необходимости помогу оставить заявку менеджеру."
)

_DEMO_RULES = (
    (("привет", "здравств", "добр"), DEMO_WELCOME),
    (("цен", "стоим", "сколько", "прайс"),
     "Стоимость зависит от задачи. Ориентиры: Telegram-бот приёма заявок — от 30 000 ₽, "
     "AI-ассистент — от 60 000 ₽, лендинг — от 25 000 ₽. Точную цену назовём после "
     "короткого обсуждения задачи."),
    (("срок", "быстро", "когда", "долго"),
     "Базового бота собираем за 3–5 дней, полную версию с базой и админ-панелью — за 1–2 недели. "
     "Сроки фиксируем до старта."),
    (("оплат", "предоплат", "договор"),
     "Работаем по предоплате 50 %, остаток — после демонстрации результата. "
     "Даём гарантию 30 дней на ошибки кода."),
    (("бот",),
     "Делаю Telegram-ботов на Python: приём заявок, запись клиентов, уведомления, интеграции. "
     "Показываю рабочую версию до оплаты."),
    (("сайт", "лендинг", "магазин"),
     "Делаю сайты и лендинги: адаптивная вёрстка, формы, заявки приходят прямо в Telegram."),
)

_DEMO_FALLBACK = (
    "Принял вопрос. Могу рассказать про услуги, цены и сроки или оформить заявку — "
    "нажмите «Оставить заявку», и менеджер свяжется."
)


def _demo_text(question: str) -> str:
    """Ответ по сценарию: ищем ключевые слова в вопросе."""
    text = (question or "").lower()
    for keys, answer in _DEMO_RULES:
        if any(key in text for key in keys):
            return answer
    return _DEMO_FALLBACK


def _demo_answer(messages: list[dict]) -> AIResult:
    """Готовит демо-ответ в формате AIResult (как будто ответила модель)."""
    question = next(
        (str(m.get("content", "")) for m in reversed(messages) if m.get("role") == "user"),
        "",
    )
    reply = _demo_text(question)
    prompt = " ".join(str(m.get("content", "")) for m in messages)
    return AIResult(
        text=reply,
        prompt_tokens=estimate_tokens(prompt),
        completion_tokens=estimate_tokens(reply),
        model="demo",
    )


# Единственный клиент на процесс
client = AIClient()


async def ask(messages: list[dict]) -> AIResult:
    """Обёртка вокруг client.ask — её вызывают обработчики.

    В демо-режиме (AI_DEMO=1 и нет ключа) отвечает по сценарию, без сети.
    """
    if is_demo():
        return _demo_answer(messages)
    return await client.ask(messages)


async def close() -> None:
    """Закрывает HTTP-соединение при остановке бота."""
    await client.close()
