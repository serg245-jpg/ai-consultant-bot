"""
Инлайн- и reply-клавиатуры бота.

Все callback-данные вынесены в константы, чтобы их нельзя было опечатать
в обработчиках. Форматы:
    menu:<раздел>             — разделы главного меню
    form:<действие>           — опрос заявки (отмена, согласие, подтверждение…)
    ai:reset                  — очистить контекст диалога с AI
    lead:<действие>:<id>      — действия администратора со заявкой
    reply:<client_id>         — ответ администратора клиенту
    rating:<lead_id>:<оценка> — оценка работы клиентом
"""

from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from storage import STATUS_DONE, STATUS_IN_WORK, STATUS_NEW, STATUS_REJECTED

# --- Главное меню -----------------------------------------------------------
CB_AI = "menu:ai"
CB_REQUEST = "menu:request"
CB_SERVICES = "menu:services"
CB_CONTACTS = "menu:contacts"
CB_FAQ = "menu:faq"
CB_BACK = "menu:back"

# --- Опрос заявки -----------------------------------------------------------
CB_CANCEL = "form:cancel"      # прервать опрос / вернуться в меню
CB_CONFIRM = "form:confirm"    # отправить заявку
CB_RESTART = "form:restart"    # заполнить заново
CB_CONSENT = "form:consent"    # согласие на обработку персональных данных

# --- Диалог с AI ------------------------------------------------------------
CB_AI_RESET = "ai:reset"       # очистить контекст диалога

# --- Действия администратора ------------------------------------------------
CB_LEAD_PREFIX = "lead:"
CB_REPLY_PREFIX = "reply:"
CB_REPLY_CANCEL = "reply-cancel"

# --- Оценка работы клиентом -------------------------------------------------
CB_RATING_PREFIX = "rating:"


def main_menu_kb() -> InlineKeyboardMarkup:
    """Главное меню бота."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="💬 Задать вопрос AI", callback_data=CB_AI))
    builder.row(InlineKeyboardButton(text="📝 Оставить заявку", callback_data=CB_REQUEST))
    builder.row(InlineKeyboardButton(text="💰 Услуги и цены", callback_data=CB_SERVICES))
    builder.row(InlineKeyboardButton(text="📞 Контакты", callback_data=CB_CONTACTS))
    builder.row(InlineKeyboardButton(text="❓ Частые вопросы", callback_data=CB_FAQ))
    return builder.as_markup()


def ai_kb() -> InlineKeyboardMarkup:
    """Кнопки под ответом AI: в заявку, новый диалог, в меню."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="📝 Оставить заявку", callback_data=CB_REQUEST))
    builder.row(InlineKeyboardButton(text="🧹 Новый диалог", callback_data=CB_AI_RESET))
    builder.row(InlineKeyboardButton(text="⬅️ В меню", callback_data=CB_BACK))
    return builder.as_markup()


def cancel_kb() -> InlineKeyboardMarkup:
    """Кнопка «Отмена» для шагов опроса."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL))
    return builder.as_markup()


# Текстовые кнопки нижней (reply) клавиатуры. Обрабатываются как обычные сообщения.
BTN_SHARE_PHONE = "📱 Отправить мой номер"
BTN_CANCEL_TEXT = "❌ Отмена"


def phone_reply_kb() -> ReplyKeyboardMarkup:
    """Нижняя клавиатура на шаге контакта: поделиться номером одной кнопкой."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SHARE_PHONE, request_contact=True)],
            [KeyboardButton(text=BTN_CANCEL_TEXT)],
        ],
        resize_keyboard=True,
        one_time_keyboard=True,
        input_field_placeholder="Телефон, @ник или e-mail",
    )


def remove_reply_kb() -> ReplyKeyboardRemove:
    """Убирает нижнюю клавиатуру после завершения опроса."""
    return ReplyKeyboardRemove()


def back_to_menu_kb() -> InlineKeyboardMarkup:
    """Кнопка возврата в главное меню для информационных разделов."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="⬅️ Назад в меню", callback_data=CB_BACK))
    return builder.as_markup()


def summary_kb(consent: bool, policy_url: str = "") -> InlineKeyboardMarkup:
    """
    Кнопки под сводкой заявки.
    Пока клиент не дал согласие на обработку ПД, кнопка отправки не показывается.
    """
    builder = InlineKeyboardBuilder()
    if consent:
        builder.row(InlineKeyboardButton(text="✅ Подтвердить и отправить", callback_data=CB_CONFIRM))
    else:
        builder.row(
            InlineKeyboardButton(text="🔒 Даю согласие на обработку ПД", callback_data=CB_CONSENT)
        )
    if policy_url:
        builder.row(InlineKeyboardButton(text="📄 Политика конфиденциальности", url=policy_url))
    builder.row(InlineKeyboardButton(text="🔁 Заполнить заново", callback_data=CB_RESTART))
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=CB_CANCEL))
    return builder.as_markup()


def lead_kb(lead_id: int, client_id: int, status: str = STATUS_NEW) -> InlineKeyboardMarkup:
    """
    Кнопки администратора под заявкой. Набор зависит от текущего статуса:
    завершённые и отклонённые заявки можно только обсудить с клиентом.
    """
    builder = InlineKeyboardBuilder()
    if status == STATUS_NEW:
        builder.row(
            InlineKeyboardButton(
                text="🛠 Взять в работу",
                callback_data=f"{CB_LEAD_PREFIX}{STATUS_IN_WORK}:{lead_id}",
            )
        )
    if status in (STATUS_NEW, STATUS_IN_WORK):
        builder.row(
            InlineKeyboardButton(
                text="✅ Завершить",
                callback_data=f"{CB_LEAD_PREFIX}{STATUS_DONE}:{lead_id}",
            )
        )
        builder.row(
            InlineKeyboardButton(
                text="⛔ Отклонить",
                callback_data=f"{CB_LEAD_PREFIX}{STATUS_REJECTED}:{lead_id}",
            )
        )
    builder.row(
        InlineKeyboardButton(text="✉️ Ответить клиенту", callback_data=f"{CB_REPLY_PREFIX}{client_id}")
    )
    return builder.as_markup()


def reply_cancel_kb() -> InlineKeyboardMarkup:
    """Кнопка отмены ответа администратора."""
    builder = InlineKeyboardBuilder()
    builder.row(InlineKeyboardButton(text="❌ Отмена", callback_data=CB_REPLY_CANCEL))
    return builder.as_markup()


def rating_kb(lead_id: int) -> InlineKeyboardMarkup:
    """Кнопки оценки работы (1..5) — клиент ставит по завершённой заявке."""
    builder = InlineKeyboardBuilder()
    builder.row(
        *[
            InlineKeyboardButton(
                text=f"{score} ⭐",
                callback_data=f"{CB_RATING_PREFIX}{lead_id}:{score}",
            )
            for score in range(1, 6)
        ]
    )
    return builder.as_markup()
