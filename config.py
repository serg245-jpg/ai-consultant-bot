"""
Конфигурация AI-бота.

Секреты и легко изменяемые данные (токен бота, ID администраторов, ключ
DeepSeek API, название компании, цены токенов) лежат в файле .env и читаются
через python-dotenv — код в git не содержит секретов.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

# Загружаем переменные из файла .env, лежащего рядом с этим модулем.
# Если переменная уже задана в окружении, load_dotenv её не перезапишет.
load_dotenv()


def _required(name: str) -> str:
    """Значение переменной окружения или понятная ошибка."""
    value = (os.getenv(name) or "").strip()
    if not value:
        raise RuntimeError(
            f"Не задана переменная окружения {name}. "
            "Скопируйте файл .env.example в .env и заполните значения."
        )
    return value


def _env(name: str, default: str = "") -> str:
    """Значение переменной окружения (пустое -> значение по умолчанию)."""
    return (os.getenv(name) or "").strip() or default


def _int_env(name: str, default: int, minimum: int = 0) -> int:
    """Читает целое число из окружения (пустое значение -> default)."""
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    if not raw.lstrip("-").isdigit():
        raise RuntimeError(f"{name} должен быть целым числом, получено: {raw!r}")
    value = int(raw)
    if value < minimum:
        raise RuntimeError(f"{name} не может быть меньше {minimum}")
    return value


def _float_env(name: str, default: float, minimum: float = 0.0) -> float:
    """Читает число с плавающей точкой из окружения (пустое -> default)."""
    raw = (os.getenv(name) or "").strip().replace(",", ".")
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as error:
        raise RuntimeError(f"{name} должен быть числом, получено: {raw!r}") from error
    if value < minimum:
        raise RuntimeError(f"{name} не может быть меньше {minimum}")
    return value


def _parse_days(raw: str) -> frozenset[int]:
    """'1-5' -> {1,2,3,4,5}, '1,2,7' -> {1,2,7}. Нумерация: 1 = понедельник."""
    days: set[int] = set()
    for chunk in raw.replace(" ", "").split(","):
        if not chunk:
            continue
        if "-" in chunk:
            start, _, end = chunk.partition("-")
            if not (start.isdigit() and end.isdigit()):
                raise RuntimeError(f"WORK_DAYS указан неверно: {raw!r} (пример: 1-5)")
            days.update(range(int(start), int(end) + 1))
        elif chunk.isdigit():
            days.add(int(chunk))
        else:
            raise RuntimeError(f"WORK_DAYS указан неверно: {raw!r} (пример: 1-5 или 1,2,6)")
    if not days or min(days) < 1 or max(days) > 7:
        raise RuntimeError("WORK_DAYS: дни недели должны быть в диапазоне 1-7 (1 = понедельник)")
    return frozenset(days)


def _parse_hours(raw: str) -> tuple[int, int]:
    """'10-19' -> (10, 19). Конечный час не включается."""
    start, _, end = raw.partition("-")
    if not (start.strip().isdigit() and end.strip().isdigit()):
        raise RuntimeError(f"WORK_HOURS указан неверно: {raw!r} (пример: 10-19)")
    start_hour, end_hour = int(start), int(end)
    if not 0 <= start_hour < end_hour <= 24:
        raise RuntimeError("WORK_HOURS: нужно 0 <= начало < конец <= 24 (пример: 10-19)")
    return start_hour, end_hour


@dataclass(frozen=True)
class Settings:
    """Настройки бота, собранные в один неизменяемый объект."""

    bot_token: str
    admin_ids: tuple[int, ...]
    company_name: str
    policy_url: str
    timezone: str
    work_days: frozenset[int]
    work_hours: tuple[int, int]
    cooldown_minutes: int

    # --- AI / LLM ---
    deepseek_api_key: str
    ai_base_url: str
    ai_model: str
    ai_temperature: float
    ai_max_tokens: int
    ai_history_limit: int
    ai_price_in: float
    ai_price_out: float
    ai_knowledge: str
    ai_demo: bool

    # --- сеть ---
    polling_timeout: int
    telegram_proxy: str

    @property
    def admin_id(self) -> int:
        """Первый администратор — основной получатель заявок (0 — если не задан)."""
        return self.admin_ids[0] if self.admin_ids else 0

    @property
    def ai_enabled(self) -> bool:
        """Включён ли AI: нужен ключ API."""
        return bool(self.deepseek_api_key)

    def is_admin(self, user_id: int | None) -> bool:
        """Входит ли пользователь в список администраторов."""
        return user_id is not None and user_id in self.admin_ids


def _load_settings() -> Settings:
    """Читает .env и собирает объект настроек."""
    raw_admins = (os.getenv("ADMIN_IDS") or os.getenv("ADMIN_ID") or "").strip()
    admin_ids: list[int] = []
    for chunk in raw_admins.replace(" ", "").split(","):
        if not chunk:
            continue
        if not chunk.lstrip("-").isdigit():
            raise RuntimeError("ADMIN_IDS/ADMIN_ID должен содержать числа, например 1000000001")
        admin_ids.append(int(chunk))
    # BOT_TOKEN и ADMIN_IDS делаем необязательными на уровне настроек:
    # они нужны только Telegram-боту (main.py проверяет их при запуске),
    # а консольному (console_chat.py) и веб-режиму (web_chat.py) они не нужны.
    return Settings(
        bot_token=_env("BOT_TOKEN"),
        admin_ids=tuple(dict.fromkeys(admin_ids)),
        company_name=_env("COMPANY_NAME", "Наша компания"),
        policy_url=_env("POLICY_URL"),
        timezone=_env("TIMEZONE", "Europe/Moscow"),
        work_days=_parse_days(_env("WORK_DAYS", "1-5")),
        work_hours=_parse_hours(_env("WORK_HOURS", "10-19")),
        cooldown_minutes=_int_env("COOLDOWN_MINUTES", 5),
        deepseek_api_key=_env("AI_API_KEY") or _env("DEEPSEEK_API_KEY"),
        ai_base_url=_env("AI_BASE_URL", "https://api.deepseek.com/v1"),
        ai_model=_env("AI_MODEL", "deepseek-chat"),
        ai_temperature=_float_env("AI_TEMPERATURE", 0.3),
        ai_max_tokens=_int_env("AI_MAX_TOKENS", 700, minimum=1),
        ai_history_limit=_int_env("AI_HISTORY_LIMIT", 8, minimum=1),
        ai_price_in=_float_env("AI_PRICE_IN", 0.27),
        ai_price_out=_float_env("AI_PRICE_OUT", 1.10),
        ai_knowledge=_env("AI_KNOWLEDGE"),
        ai_demo=_env("AI_DEMO").lower() in {"1", "true", "yes", "on"},
        polling_timeout=_int_env("POLLING_TIMEOUT", 9, minimum=1),
        telegram_proxy=_env("TELEGRAM_PROXY"),
    )


def now_local() -> datetime:
    """Текущее время в часовом поясе из настроек (иначе — UTC)."""
    try:
        return datetime.now(ZoneInfo(settings.timezone))
    except Exception:  # нет tzdata или неизвестное имя пояса
        return datetime.now(timezone.utc)


def is_working_time(moment: datetime | None = None) -> tuple[bool, str]:
    """
    Рабочие часы или нет. Возвращает (работаем ли сейчас, пояснение):
    «выходной день», «не рабочее время», «рабочее время».
    """
    moment = moment or now_local()
    if moment.isoweekday() not in settings.work_days:
        return False, "выходной день"
    start_hour, end_hour = settings.work_hours
    if not start_hour <= moment.hour < end_hour:
        return False, "не рабочее время"
    return True, "рабочее время"


# Единственный экземпляр настроек, который импортируют остальные модули
settings = _load_settings()
