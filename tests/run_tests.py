r"""
Автотесты AI-бота: реальные апдейты прогоняются через Dispatcher с заглушкой
Telegram, а модель (DeepSeek) подменяется заглушкой ai.ask — сеть не нужна.

Запуск из корня проекта:
    .\.venv\Scripts\python.exe tests\run_tests.py

Тесты работают с отдельным файлом базы (tests/test_dialogs.db) и не трогают
рабочие данные.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

ADMIN_ID = 1000000001
CLIENT_ID = 1887499857
STRANGER_ID = 777888999

# Настройки подставляем до импорта config, чтобы не требовался рабочий .env
os.environ.update(
    {
        "BOT_TOKEN": "123456789:TESTTOKEN",
        "ADMIN_IDS": str(ADMIN_ID),
        "COMPANY_NAME": "Студия «Тест»",
        "POLICY_URL": "https://example.com/privacy",
        "TIMEZONE": "Europe/Moscow",
        "WORK_DAYS": "1-5",
        "WORK_HOURS": "10-19",
        "COOLDOWN_MINUTES": "5",
        "DEEPSEEK_API_KEY": "test-key",
        "AI_BASE_URL": "https://api.deepseek.com/v1",
        "AI_MODEL": "deepseek-chat",
        "AI_TEMPERATURE": "0.3",
        "AI_MAX_TOKENS": "700",
        "AI_HISTORY_LIMIT": "8",
        "AI_PRICE_IN": "0.27",
        "AI_PRICE_OUT": "1.10",
    }
)

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.fsm.context import FSMContext  # noqa: E402
from aiogram.fsm.storage.base import StorageKey  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage  # noqa: E402
from aiogram.methods import (  # noqa: E402
    AnswerCallbackQuery,
    CopyMessage,
    EditMessageText,
    SendDocument,
    SendMessage,
)
from aiogram.types import Chat, Message, Update  # noqa: E402

import admin_handlers  # noqa: E402
import ai  # noqa: E402
import handlers  # noqa: E402
import prompts  # noqa: E402
import storage  # noqa: E402
from config import is_working_time, settings  # noqa: E402
from keyboards import (  # noqa: E402
    CB_AI,
    CB_AI_RESET,
    CB_BACK,
    CB_CANCEL,
    CB_CONFIRM,
    CB_CONSENT,
    CB_CONTACTS,
    CB_FAQ,
    CB_LEAD_PREFIX,
    CB_RATING_PREFIX,
    CB_REPLY_PREFIX,
    CB_REQUEST,
    CB_SERVICES,
)

# Отдельная база для тестов
storage.DB_PATH = BASE_DIR / "tests" / "test_dialogs.db"
storage.DB_PATH.unlink(missing_ok=True)

ADMIN = {"id": ADMIN_ID, "is_bot": False, "first_name": "БотСергей", "language_code": "ru"}
CLIENT = {"id": CLIENT_ID, "is_bot": False, "first_name": "Инна", "language_code": "ru"}
STRANGER = {"id": STRANGER_ID, "is_bot": False, "first_name": "Чужой", "language_code": "ru"}

# Текст, которым заглушка «отвечает» вместо модели
AI_REPLY = "Здравствуйте! Бот для приёма заявок стоит от 30 000 ₽."

PROBLEMS: list[str] = []


class MockSession(BaseSession):
    """Заглушка Telegram API: записывает вызванные методы вместо отправки в сеть."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list = []

    async def close(self) -> None:
        return None

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        if False:
            yield b""

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        now = dt.datetime.now(dt.timezone.utc)
        if isinstance(method, SendMessage):
            return Message(
                message_id=len(self.calls),
                date=now,
                chat=Chat(id=method.chat_id, type="private"),
                text=method.text,
            )
        if isinstance(method, EditMessageText):
            return Message(
                message_id=method.message_id or 1,
                date=now,
                chat=Chat(id=method.chat_id or ADMIN_ID, type="private"),
                text=method.text,
            )
        if isinstance(method, (SendDocument, CopyMessage)):
            return Message(
                message_id=len(self.calls),
                date=now,
                chat=Chat(id=method.chat_id, type="private"),
            )
        return True


def msg_payload(update_id: int, user: dict, text: str | None = None, **extra) -> dict:
    message = {
        "message_id": update_id,
        "date": int(time.time()),
        "chat": {"id": user["id"], "type": "private"},
        "from": user,
    }
    if text is not None:
        message["text"] = text
    message.update(extra)
    return {"update_id": update_id, "message": message}


def cb_payload(update_id: int, user: dict, data: str) -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": str(update_id),
            "from": user,
            "chat_instance": "ci",
            "data": data,
            "message": {
                "message_id": update_id,
                "date": int(time.time()),
                "chat": {"id": user["id"], "type": "private"},
                "from": {"id": 42, "is_bot": True, "first_name": "Bot"},
                "text": "предыдущее сообщение",
            },
        },
    }


def check(condition: bool, label: str) -> None:
    """Мягкая проверка: не роняет прогон, а собирает список проблем."""
    if condition:
        print(f"  OK   {label}")
    else:
        print(f"  FAIL {label}")
        PROBLEMS.append(label)


def texts(markup) -> list[str]:
    if markup is None:
        return []
    return [button.text for row in markup.inline_keyboard for button in row]


def has(markup, needle: str) -> bool:
    return any(needle in text for text in texts(markup))


def section(title: str) -> None:
    print("")
    print(f"=== {title} ===")


async def main() -> None:
    session = MockSession()
    bot = Bot(
        token="123456789:TESTTOKEN",
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(admin_handlers.router)   # админский раньше клиентского
    dp.include_router(handlers.router)

    storage.init_db()

    # --- заглушка модели -----------------------------------------------------
    captured: list[list[dict]] = []

    async def fake_ask(messages):
        captured.append(list(messages))
        return ai.AIResult(
            text=AI_REPLY, prompt_tokens=120, completion_tokens=30, model="deepseek-chat"
        )

    async def failing_ask(messages):
        raise ai.AIError("нет связи с моделью")

    ai.ask = fake_ask                     # type: ignore[assignment]
    ai.is_configured = lambda: True       # type: ignore[assignment]

    counter = 0
    client_key = StorageKey(bot_id=bot.id, chat_id=CLIENT_ID, user_id=CLIENT_ID)
    admin_key = StorageKey(bot_id=bot.id, chat_id=ADMIN_ID, user_id=ADMIN_ID)

    def new_id() -> int:
        nonlocal counter
        counter += 1
        return counter

    async def feed(payload: dict) -> list:
        session.calls.clear()
        update = Update.model_validate(payload, context={"bot": bot})
        await dp.feed_update(bot, update)
        return list(session.calls)

    async def client_text(text: str, **extra) -> list:
        return await feed(msg_payload(new_id(), CLIENT, text, **extra))

    async def client_press(data: str) -> list:
        return await feed(cb_payload(new_id(), CLIENT, data))

    async def admin_text(text: str) -> list:
        return await feed(msg_payload(new_id(), ADMIN, text))

    async def admin_press(data: str) -> list:
        return await feed(cb_payload(new_id(), ADMIN, data))

    async def state(key) -> str:
        return str(await dp.storage.get_state(key))

    # ------------------------------------------------------------------ 1 ----
    section("1. Меню и информационные разделы")
    calls = await client_text("/start")
    check("AI-консультант" in calls[0].text and "Студия «Тест»" in calls[0].text,
          "приветствие называет компанию и роль AI")
    check(
        texts(calls[0].reply_markup)
        == ["💬 Задать вопрос AI", "📝 Оставить заявку", "💰 Услуги и цены",
            "📞 Контакты", "❓ Частые вопросы"],
        "главное меню из 5 кнопок",
    )

    calls = await client_press(CB_SERVICES)
    check("Услуги и цены" in calls[0].text, "раздел «Услуги» открывается")
    check(has(calls[0].reply_markup, "Назад в меню"), "в разделе есть «Назад в меню»")

    calls = await client_press(CB_CONTACTS)
    check("Контакты" in calls[0].text, "раздел «Контакты» открывается")

    calls = await client_press(CB_FAQ)
    check("Частые вопросы" in calls[0].text, "раздел FAQ открывается")

    calls = await client_press(CB_BACK)
    check("Главное меню" in calls[0].text, "«Назад в меню» работает")

    calls = await client_press(CB_AI)
    check("AI" in calls[0].text and has(calls[0].reply_markup, "Оставить заявку"),
          "раздел «Задать вопрос AI» с кнопкой заявки")

    # ------------------------------------------------------------------ 2 ----
    section("2. Диалог с AI")
    captured.clear()
    calls = await client_text("Сколько стоит бот для заявок?")
    answered = [
        c for c in calls
        if isinstance(c, SendMessage) and c.chat_id == CLIENT_ID and AI_REPLY in (c.text or "")
    ]
    check(bool(answered), "AI-ответ доставлен клиенту")
    check(has(answered[0].reply_markup, "Оставить заявку") and has(answered[0].reply_markup, "Новый диалог"),
          "под ответом AI есть кнопки действий")
    check(bool(captured) and captured[0][0]["role"] == "system",
          "в модель ушёл системный промпт (роль system)")
    check("Студия «Тест»" in captured[0][0]["content"], "в промпте есть название компании")
    check(any(m["role"] == "user" and "Сколько стоит" in m["content"] for m in captured[0]),
          "вопрос клиента передан в модель")

    history = storage.history(CLIENT_ID, 10)
    roles = [m["role"] for m in history]
    check(roles[:2] == ["user", "assistant"], "вопрос и ответ сохранены в истории")

    captured.clear()
    await client_text("А сколько времени займёт?")
    check(any(m["role"] == "assistant" and AI_REPLY in m["content"] for m in captured[0]),
          "предыдущий ответ AI передаётся как контекст диалога")

    calls = await client_text("/reset")
    check(storage.history(CLIENT_ID, 10) == [], "команда /reset очищает историю диалога")

    calls = await client_press(CB_AI_RESET)
    check("очищена" in calls[0].text, "кнопка «Новый диалог» очищает историю")

    # ------------------------------------------------------------------ 3 ----
    section("3. AI не настроен — вопрос уходит менеджеру")
    ai.is_configured = lambda: False       # type: ignore[assignment]
    captured.clear()
    calls = await client_text("Есть ли скидки на поддержку?")
    check(
        any(isinstance(c, SendMessage) and c.chat_id == ADMIN_ID and "Сообщение от клиента" in (c.text or "")
            for c in calls),
        "вопрос переслан администратору (AI выключен)",
    )
    check(any(isinstance(c, CopyMessage) for c in calls), "само сообщение скопировано менеджеру")
    check(
        any(isinstance(c, SendMessage) and c.chat_id == CLIENT_ID and "менеджеру" in (c.text or "")
            for c in calls),
        "клиент предупреждён, что ответит менеджер",
    )
    check(not captured, "модель при выключенном AI не вызывается")
    ai.is_configured = lambda: True        # type: ignore[assignment]

    # ------------------------------------------------------------------ 4 ----
    section("4. Сбой модели — мягкая деградация")
    ai.ask = failing_ask                   # type: ignore[assignment]
    calls = await client_text("Вопрос во время сбоя модели")
    check(
        any(isinstance(c, SendMessage) and c.chat_id == CLIENT_ID and "Не удалось получить ответ" in (c.text or "")
            for c in calls),
        "клиент получил понятное сообщение о сбое",
    )
    check(
        any(isinstance(c, SendMessage) and c.chat_id == ADMIN_ID and "Сообщение от клиента" in (c.text or "")
            for c in calls),
        "администратор уведомлён о недоступности AI",
    )
    ai.ask = fake_ask                      # type: ignore[assignment]

    # ------------------------------------------------------------------ 5 ----
    section("5. Опрос заявки и согласие на обработку персональных данных")
    calls = await client_press(CB_REQUEST)
    check("Шаг 1 из 3" in calls[0].text, "запущен шаг 1 (имя)")
    check(await state(client_key) == "LeadForm:name", "FSM клиента = LeadForm:name")

    calls = await client_text("И")
    check("имя обычным текстом" in calls[0].text, "слишком короткое имя отклонено")

    await client_text("Инна")
    check(await state(client_key) == "LeadForm:contact", "FSM клиента = LeadForm:contact")

    calls = await client_text("просто текст")
    check("не телефон" in calls[0].text, "некорректный контакт отклонён с подсказкой")

    calls = await client_text("@inna_design")
    check("Шаг 3 из 3" in calls[0].text, "запущен шаг 3 (задача)")
    check(await state(client_key) == "LeadForm:task", "FSM клиента = LeadForm:task")

    calls = await client_text("Нужен бот с AI-консультантом")
    summary = calls[0]
    check("Проверьте заявку" in summary.text, "показана сводка заявки")
    check("ещё не дано" in summary.text, "видно, что согласия на обработку ПД нет")
    check(has(summary.reply_markup, "Даю согласие"), "есть кнопка согласия")
    check(not has(summary.reply_markup, "Подтвердить"), "без согласия кнопки отправки нет")

    calls = await client_press(CB_CONFIRM)
    check(
        any(isinstance(c, AnswerCallbackQuery) and c.show_alert for c in calls),
        "отправка без согласия заблокирована",
    )
    check(not storage.list_leads(), "заявка при этом не создана")

    calls = await client_press(CB_CONSENT)
    check("Согласие на обработку ПД получено" in calls[0].text, "согласие отмечено в сводке")
    check(has(calls[0].reply_markup, "Подтвердить"), "появилась кнопка «Подтвердить»")

    calls = await client_press(CB_CONFIRM)
    admin_msg = calls[0]
    check(isinstance(admin_msg, SendMessage) and admin_msg.chat_id == ADMIN_ID, "заявка ушла администратору")
    check("Заявка #1" in admin_msg.text, "в карточке есть номер заявки")
    check("Инна" in admin_msg.text and "@inna_design" in admin_msg.text, "в карточке имя и контакт")
    check(has(admin_msg.reply_markup, "Взять в работу"), "есть кнопка «Взять в работу»")
    check("Спасибо" in calls[1].text, "клиент получил благодарность")
    check(await state(client_key) == "None", "состояние клиента сброшено")

    leads = storage.list_leads()
    check(len(leads) == 1 and leads[0]["status"] == storage.STATUS_NEW, "заявка сохранена со статусом new")
    check(leads[0]["client_id"] == CLIENT_ID, "в базе верный Telegram ID клиента")

    # ------------------------------------------------------------------ 6 ----
    section("6. Статусы заявки и оценка работы")
    lead_id = storage.list_leads()[0]["id"]

    calls = await admin_press(f"{CB_LEAD_PREFIX}{storage.STATUS_IN_WORK}:{lead_id}")
    check(storage.get_lead(lead_id)["status"] == storage.STATUS_IN_WORK, "статус заявки -> в работе")
    check(
        any(isinstance(c, SendMessage) and "принята в работу" in (c.text or "") for c in calls),
        "клиент уведомлён о смене статуса",
    )
    check(any(isinstance(c, EditMessageText) for c in calls), "карточка у админа обновлена")

    calls = await admin_press(f"{CB_LEAD_PREFIX}{storage.STATUS_DONE}:{lead_id}")
    check(storage.get_lead(lead_id)["status"] == storage.STATUS_DONE, "статус заявки -> выполнена")
    done_msg = next(c for c in calls if isinstance(c, SendMessage) and c.chat_id == CLIENT_ID)
    check(has(done_msg.reply_markup, "⭐"), "клиенту предложено оценить работу")
    rating_cb = [b.callback_data for row in done_msg.reply_markup.inline_keyboard for b in row][-1]
    check(str(rating_cb).startswith(CB_RATING_PREFIX), "callback оценки корректный")

    calls = await client_press(rating_cb)
    check(storage.get_lead(lead_id)["rating"] == 5, "оценка 5 сохранена в базе")
    check("Спасибо за оценку" in calls[0].text, "клиент поблагодарил за оценку")
    check(
        any(isinstance(c, SendMessage) and "5/5" in (c.text or "") for c in calls),
        "администратор узнал об оценке",
    )

    calls = await feed(cb_payload(new_id(), STRANGER, f"{CB_LEAD_PREFIX}{storage.STATUS_REJECTED}:{lead_id}"))
    check(
        any(isinstance(c, AnswerCallbackQuery) and c.show_alert for c in calls),
        "посторонний не может менять статус заявки",
    )
    check(storage.get_lead(lead_id)["status"] == storage.STATUS_DONE, "статус не изменился")

    # ------------------------------------------------------------------ 7 ----
    section("7. Команды администратора, /stats и доступ")
    calls = await admin_text("/adminhelp")
    check("Команды администратора" in calls[0].text, "/adminhelp показывает список команд")

    calls = await admin_text("/stats")
    stats_text = calls[0].text
    check("Статистика" in stats_text and "AI-консультант" in stats_text, "/stats показывает блок AI")
    check("Диалогов" in stats_text and "Оценка расхода" in stats_text, "в /stats есть диалоги и расход")
    check("Ответов AI" in stats_text and "Токены" in stats_text, "в /stats есть ответы и токены")
    check("5 / 5" in stats_text or "5.0 / 5" in stats_text, "в статистике есть средняя оценка")

    calls = await admin_text("/leads 5")
    check("Последние заявки" in calls[0].text, "/leads показывает список заявок")

    calls = await admin_text(f"/find {CLIENT_ID}")
    check("Заявка #" in calls[0].text, "/find ищет по Telegram ID клиента")
    check(has(calls[0].reply_markup, "Ответить клиенту"), "в найденной заявке есть кнопки действий")

    calls = await admin_text("/export")
    check(any(isinstance(c, SendDocument) for c in calls), "/export отправляет CSV-файл")
    check(admin_handlers.EXPORT_PATH.exists(), "CSV-файл создан на диске")

    calls = await admin_text("/pause")
    check(storage.is_paused() and "паузе" in calls[0].text, "/pause останавливает приём заявок")
    calls = await client_press(CB_REQUEST)
    check("приостановлен" in calls[0].text, "клиент видит сообщение о паузе")
    calls = await admin_text("/resume")
    check(not storage.is_paused() and "возобновлён" in calls[0].text, "/resume возобновляет приём")

    calls = await admin_text("/broadcast Всем привет!")
    check("Рассылка завершена" in calls[-1].text, "/broadcast рассылает сообщение клиентам")

    calls = await feed(msg_payload(new_id(), STRANGER, "/stats"))
    check("только администратору" in calls[0].text, "постороннему /stats недоступна")
    calls = await feed(msg_payload(new_id(), STRANGER, "/pause"))
    check("только администратору" in calls[0].text, "постороннему /pause недоступна")

    calls = await admin_text("случайный текст от администратора")
    check("Вы администратор" in calls[0].text, "администратору показывается подсказка, а не меню")

    # ------------------------------------------------------------------ 8 ----
    section("8. Ответ менеджера, экранирование и вспомогательные функции")
    calls = await admin_press(f"{CB_REPLY_PREFIX}{CLIENT_ID}")
    check(
        any(isinstance(c, SendMessage) and "Напишите ответ клиенту" in (c.text or "") for c in calls),
        "администратору предложено написать ответ",
    )
    check(await state(admin_key) == "AdminReply:text", "FSM администратора = AdminReply:text")
    calls = await admin_text("Да, конечно! Расскажу подробнее.")
    check(
        any(isinstance(c, SendMessage) and c.chat_id == CLIENT_ID and "Сообщение от менеджера" in (c.text or "")
            for c in calls),
        "ответ доставлен клиенту",
    )
    check("Ответ отправлен клиенту" in calls[-1].text, "администратор получил подтверждение")

    card = storage.lead_card(
        {
            "id": 99, "created_at": "2027-01-01 10:00:00", "client_id": 1, "username": None,
            "name": "<b>Хакер</b>", "contact": "@x", "task": "a & b", "source": None,
            "status": storage.STATUS_NEW, "rating": None,
        }
    )
    check("&lt;b&gt;Хакер&lt;/b&gt;" in card and "a &amp; b" in card, "HTML в данных клиента экранируется")

    check(handlers._is_valid_contact("+7 900 111-22-33"), "телефон распознаётся как контакт")
    check(not handlers._is_valid_contact("привет"), "произвольный текст не считается контактом")
    check(ai.estimate_tokens("") == 0, "оценка токенов пустой строки = 0")
    check(ai.estimate_tokens("abcdef") == 2, "оценка токенов: 6 символов -> 2")

    sample = ai.AIResult(text="ок", prompt_tokens=1_000_000, completion_tokens=0, model="deepseek-chat")
    check(abs(sample.cost_usd - settings.ai_price_in) < 1e-9, "стоимость считается по цене входных токенов")
    failed_history = storage.history(CLIENT_ID, 20)
    check(
        bool(failed_history) and not any(m["role"] == "assistant" for m in failed_history),
        "при выключенном/сбойном AI ответы не сохраняются в историю",
    )

    monday_noon = dt.datetime(2026, 1, 5, 12, 0)   # понедельник
    sunday_noon = dt.datetime(2026, 1, 4, 12, 0)   # воскресенье
    check(is_working_time(monday_noon) == (True, "рабочее время"), "понедельник 12:00 — рабочее время")
    check(is_working_time(sunday_noon)[1] == "выходной день", "воскресенье — выходной день")

    context = FSMContext(storage=dp.storage, key=client_key)
    await feed(msg_payload(new_id(), CLIENT, "/start insta_promo"))
    data = await context.get_data()
    check(data.get("source") == "insta_promo", "источник заявки сохранён из deep-link")

    # ------------------------------------------------------------------ 9 ----
    section("9. Итоги")
    await bot.session.close()
    try:
        storage.connection().close()
    except Exception:  # соединение уже закрыто
        pass
    storage.DB_PATH.unlink(missing_ok=True)
    admin_handlers.EXPORT_PATH.unlink(missing_ok=True)

    print("")
    if PROBLEMS:
        print(f"ПРОБЛЕМЫ ({len(PROBLEMS)}):")
        for problem in PROBLEMS:
            print(f"  - {problem}")
        raise SystemExit(1)
    print("ВСЕ ТЕСТЫ ПРОЙДЕНЫ")


if __name__ == "__main__":
    asyncio.run(main())

