"""
Клиентский сценарий AI-бота: меню, диалог с AI (DeepSeek), передача заявки
менеджеру, информационные разделы и оценка работы.

AI отвечает на любое сообщение вне опроса заявки. Если ключ API не задан
или модель недоступна, сообщение пересылается менеджеру — клиент без ответа
не остаётся.
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import re

from aiogram import Bot, F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import ai
import prompts
import storage
from config import is_working_time, settings
from keyboards import (
    BTN_CANCEL_TEXT,
    BTN_SHARE_PHONE,
    CB_AI,
    CB_AI_RESET,
    CB_BACK,
    CB_CANCEL,
    CB_CONFIRM,
    CB_CONSENT,
    CB_CONTACTS,
    CB_FAQ,
    CB_RATING_PREFIX,
    CB_REQUEST,
    CB_RESTART,
    CB_SERVICES,
    ai_kb,
    back_to_menu_kb,
    cancel_kb,
    lead_kb,
    main_menu_kb,
    phone_reply_kb,
    remove_reply_kb,
    summary_kb,
)
from states import LeadForm

logger = logging.getLogger(__name__)

router = Router(name="client")

# --- Тексты -----------------------------------------------------------------
WELCOME_TEXT = (
    f"👋 Здравствуйте! Я AI-консультант {settings.company_name}.\n\n"
    "Спросите что угодно об услугах, ценах и сроках — отвечу сразу, "
    "круглосуточно. Если понадобится человек, оставьте заявку — передам менеджеру."
)

MAIN_MENU_TEXT = "🏠 <b>Главное меню</b>\nВыберите нужный раздел:"

AI_INTRO = (
    "💬 <b>Задайте вопрос AI</b>\n\n"
    "Напишите ваш вопрос обычным сообщением — отвечу сразу. "
    "Можно спросить про цены, сроки, что входит в услугу."
)

SERVICES_TEXT = (
    "💰 <b>Услуги и цены</b>\n\n"
    "• Telegram-бот приёма заявок — от 30 000 ₽\n"
    "• AI-ассистент для бизнеса — от 60 000 ₽\n"
    "• Лендинг под ключ — от 25 000 ₽\n"
    "• Интернет-магазин — от 120 000 ₽\n"
    "• Доработки и поддержка — 2 500 ₽/час\n\n"
    "Точную стоимость назовём после обсуждения задачи — напишите вопрос или оставьте заявку."
)

_WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
_days = sorted(settings.work_days)
WORK_SCHEDULE = (
    f"{_WEEKDAYS[_days[0] - 1]}–{_WEEKDAYS[_days[-1] - 1]} "
    f"{settings.work_hours[0]}:00–{settings.work_hours[1]}:00"
)

CONTACTS_TEXT = (
    "📞 <b>Контакты</b>\n\n"
    "Telegram: @your_manager\n"
    "E-mail: hello@example.com\n"
    "Адрес: г. Москва, ул. Примерная, д. 1\n"
    f"График работы менеджера: {WORK_SCHEDULE}\n\n"
    "AI-консультант отвечает круглосуточно."
)

FAQ_TEXT = (
    "❓ <b>Частые вопросы</b>\n\n"
    "<b>Сколько стоит бот?</b>\n"
    "Базовый приём заявок — от 30 000 ₽, полный с базой и админ-панелью — 90 000 ₽.\n\n"
    "<b>Как быстро сделаете?</b>\n"
    "Базовый бот — 3–5 дней, полный — 1–2 недели.\n\n"
    "<b>Что с оплатой?</b>\n"
    "Предоплата 50 %, остаток после демонстрации; гарантия 30 дней на ошибки кода.\n\n"
    f"<b>Когда отвечает человек?</b>\n{WORK_SCHEDULE} (AI — круглосуточно)."
)

ASK_NAME = "📝 <b>Шаг 1 из 3.</b> Как вас зовут? Напишите имя."
ASK_CONTACT = (
    "📱 <b>Шаг 2 из 3.</b> Как с вами связаться?\n"
    "Напишите телефон, ник в Telegram или e-mail — "
    "либо нажмите кнопку «Отправить мой номер» ниже."
)
ASK_TASK = "🗒 <b>Шаг 3 из 3.</b> Опишите задачу: что нужно сделать?"
ASK_TASK_HINT = "Опишите задачу обычным текстом."

TEXT_ONLY = "Пожалуйста, отправьте ответ обычным текстом."
INVALID_CONTACT = (
    "Похоже, это не телефон, ник и не e-mail. Примеры: "
    "+7 900 111-22-33, @ivan, ivan@mail.ru"
)
SUMMARY_HEADER = "🔎 <b>Проверьте заявку перед отправкой:</b>\n\n"
CONSENT_REQUIRED = (
    "🔒 Чтобы отправить заявку, нужно согласие на обработку персональных данных.\n"
    "Нажмите кнопку «Даю согласие на обработку ПД»."
)
CONSENT_DONE = "🔒 Согласие на обработку ПД получено."
CONSENT_NEEDED = "🔒 Согласие на обработку персональных данных ещё не дано."
COOLDOWN_TEXT = (
    "Вы уже отправляли заявку недавно — она у менеджера.\n"
    "Если нужно что-то добавить, просто напишите сообщением."
)
THANKS_TEXT = "✅ Спасибо! Заявка #{lead_id} передана менеджеру — мы скоро свяжемся с вами."
SEND_ERROR_TEXT = (
    "⚠️ Не удалось передать заявку менеджеру.\n"
    "Пожалуйста, напишите нам напрямую — контакты в разделе «Контакты»."
)
CLIENT_HELP_TEXT = (
    "🤖 <b>Что умеет этот бот</b>\n\n"
    "/start или /menu — главное меню\n"
    "/reset — очистить историю диалога с AI\n"
    "/myid — узнать свой Telegram ID\n\n"
    "Просто напишите вопрос — AI-консультант ответит сразу. "
    "Нужен человек — нажмите «Оставить заявку»."
)
STALE_BUTTON_TEXT = "Эта кнопка устарела. Введите /start, чтобы начать заново."
CANCEL_DONE = "Опрос отменён, ничего не отправлено."

AI_OFF_TEXT = (
    "🤖 AI-консультант сейчас не подключён, поэтому я передал ваш вопрос менеджеру — "
    "он ответит в этот чат. Можно также оставить заявку."
)
AI_ERROR_TEXT = (
    "⚠️ Не удалось получить ответ от AI.\n"
    "Я передал ваш вопрос менеджеру — ответит в этот чат. Можно оставить заявку."
)
AI_RESET_DONE = "🧹 История диалога очищена. Задавайте новый вопрос!"
FORWARDED_TEXT = "📨 Передал ваш вопрос менеджеру — ответ придёт в этот чат."

# Ограничения длины — защита от «полотна» текста и лишних токенов
MAX_QUESTION_LEN = 1000
MAX_NAME_LEN = 100
MAX_CONTACT_LEN = 100
MAX_TASK_LEN = 1000

PHONE_RE = re.compile(r"^\+?[\d\s\-()]{6,20}$")
NICK_RE = re.compile(r"^@[A-Za-z0-9_]{4,32}$")
EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[A-Za-z]{2,}$")
URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)


# --- Вспомогательные функции ------------------------------------------------

def _clean_text(raw: str | None, limit: int) -> str | None:
    """Убирает лишние пробелы/переносы и обрезает слишком длинный текст."""
    if not raw:
        return None
    value = " ".join(raw.split())
    return value[:limit] if value else None


def _is_valid_contact(value: str) -> bool:
    """Похоже ли введённое на телефон, ник, e-mail или ссылку."""
    value = value.strip()
    if NICK_RE.match(value) or EMAIL_RE.match(value) or URL_RE.match(value):
        return True
    digits = sum(char.isdigit() for char in value)
    if PHONE_RE.match(value) and digits >= 6:
        return True
    return digits >= 6 and len(value) <= MAX_CONTACT_LEN


def _summary_text(data: dict) -> str:
    """Сводка заявки для клиента (с пометкой о согласии на обработку ПД)."""
    consent_line = CONSENT_DONE if data.get("consent") else CONSENT_NEEDED
    return (
        SUMMARY_HEADER
        + f"👤 <b>Имя:</b> {html.escape(data.get('name') or '—')}\n"
        + f"📞 <b>Контакт:</b> {html.escape(data.get('contact') or '—')}\n"
        + f"📝 <b>Задача:</b> {html.escape(data.get('task') or '—')}\n"
        + f"\n{consent_line}"
    )


async def _safe_edit(callback: CallbackQuery, text: str, reply_markup=None) -> None:
    """Правит сообщение с кнопками, а если не получилось — отправляет новое."""
    message = callback.message
    if message is not None:
        try:
            await message.edit_text(text, reply_markup=reply_markup)
            return
        except TelegramAPIError:
            logger.warning("Не удалось отредактировать сообщение, отправляю новое")
    chat_id = message.chat.id if message is not None else callback.from_user.id
    await callback.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup)


async def _notify_admins(bot: Bot, lead: dict) -> bool:
    """Отправляет карточку заявки всем администраторам. True — если доставлено."""
    text = storage.lead_card(lead)
    delivered = 0
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(
                chat_id=admin_id,
                text=text,
                reply_markup=lead_kb(lead["id"], lead["client_id"], lead["status"]),
            )
            delivered += 1
        except TelegramAPIError:
            logger.exception("Заявка #%s не доставлена администратору %s", lead["id"], admin_id)
    return delivered > 0


async def _forward_to_admins(bot: Bot, message: Message, reason: str) -> int:
    """Пересылает сообщение клиента менеджерам (когда AI недоступен)."""
    user = message.from_user
    username_line = f"🔗 @{html.escape(user.username)}" if user.username else "🔗 username не указан"
    header = (
        f"💬 <b>Сообщение от клиента</b> ({html.escape(reason)})\n"
        f"👤 {html.escape(user.full_name)}\n"
        f"🆔 <code>{user.id}</code>\n"
        f"{username_line}"
    )
    delivered = 0
    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(chat_id=admin_id, text=header)
            await bot.copy_message(
                chat_id=admin_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
            delivered += 1
        except TelegramAPIError:
            logger.exception("Не удалось переслать сообщение клиента %s", user.id)
    return delivered


async def _start_survey(callback: CallbackQuery, state: FSMContext) -> None:
    """Начинает опрос заявки: сбрасывает данные, но сохраняет источник (deep-link)."""
    data = await state.get_data()
    source = data.get("source")
    await state.clear()
    await state.update_data(name=None, contact=None, task=None, consent=False, source=source)
    await state.set_state(LeadForm.name)
    await _safe_edit(callback, ASK_NAME, cancel_kb())


def _contact_from(message: Message) -> str | None:
    """Достаёт контакт из нажатия кнопки «Отправить мой номер»."""
    contact = message.contact
    if contact is None:
        return None
    phone = (contact.phone_number or "").strip()
    if phone and not phone.startswith("+"):
        phone = "+" + phone
    extra: list[str] = []
    username = getattr(contact, "username", None)
    if username:
        extra.append(f"(@{username})")
    return " ".join([phone, *extra]).strip() or None


# --- Команды и разделы главного меню ----------------------------------------

@router.message(CommandStart(deep_link=True))
async def cmd_start_deeplink(message: Message, state: FSMContext, command: CommandObject) -> None:
    """ /start с параметром (t.me/бот?start=insta): запоминаем источник заявки."""
    await state.clear()
    source = _clean_text(command.args, 64)
    if source:
        await state.update_data(source=source)
        logger.info("Клиент %s пришёл из источника %s", message.from_user.id, source)
    await message.answer(WELCOME_TEXT, reply_markup=main_menu_kb())


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    """Команда /start: приветствие и главное меню."""
    await state.clear()
    await message.answer(WELCOME_TEXT, reply_markup=main_menu_kb())


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext) -> None:
    """Команда /menu: вернуться в главное меню."""
    await state.clear()
    await message.answer(MAIN_MENU_TEXT, reply_markup=main_menu_kb())


@router.message(Command("myid"))
async def cmd_myid(message: Message) -> None:
    """Команда /myid: показывает Telegram ID (удобно для настройки ADMIN_IDS)."""
    await message.answer(f"🆔 Ваш Telegram ID: <code>{message.from_user.id}</code>")


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext) -> None:
    """Команда /help: что умеет бот."""
    await state.clear()
    await message.answer(CLIENT_HELP_TEXT, reply_markup=main_menu_kb())


@router.message(Command("reset"))
async def cmd_reset(message: Message, state: FSMContext) -> None:
    """Команда /reset: очистить историю диалога с AI."""
    await state.clear()
    removed = storage.clear_history(message.from_user.id)
    logger.info("Клиент %s очистил диалог (%s сообщений)", message.from_user.id, removed)
    await message.answer(AI_RESET_DONE, reply_markup=main_menu_kb())


@router.message(F.text == BTN_CANCEL_TEXT)
async def msg_cancel_button(message: Message, state: FSMContext) -> None:
    """Кнопка «Отмена» нижней клавиатуры."""
    await state.clear()
    await message.answer(f"{CANCEL_DONE}\n\n{MAIN_MENU_TEXT}", reply_markup=main_menu_kb())


@router.callback_query(F.data == CB_AI)
async def cb_ai(callback: CallbackQuery, state: FSMContext) -> None:
    """Раздел «Задать вопрос AI»."""
    await state.clear()
    await _safe_edit(callback, AI_INTRO, ai_kb())
    await callback.answer()


@router.callback_query(F.data == CB_AI_RESET)
async def cb_ai_reset(callback: CallbackQuery, state: FSMContext) -> None:
    """Очистить контекст диалога с AI."""
    await state.clear()
    storage.clear_history(callback.from_user.id)
    await _safe_edit(callback, AI_RESET_DONE, main_menu_kb())
    await callback.answer("Диалог очищен")


@router.callback_query(F.data == CB_SERVICES)
async def cb_services(callback: CallbackQuery, state: FSMContext) -> None:
    """Раздел «Услуги и цены»."""
    await state.clear()
    await _safe_edit(callback, SERVICES_TEXT, back_to_menu_kb())
    await callback.answer()


@router.callback_query(F.data == CB_CONTACTS)
async def cb_contacts(callback: CallbackQuery, state: FSMContext) -> None:
    """Раздел «Контакты»."""
    await state.clear()
    await _safe_edit(callback, CONTACTS_TEXT, back_to_menu_kb())
    await callback.answer()


@router.callback_query(F.data == CB_FAQ)
async def cb_faq(callback: CallbackQuery, state: FSMContext) -> None:
    """Раздел «Частые вопросы»."""
    await state.clear()
    await _safe_edit(callback, FAQ_TEXT, back_to_menu_kb())
    await callback.answer()


@router.callback_query(F.data.in_({CB_BACK, CB_CANCEL}))
async def cb_back_or_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    """«Назад в меню» и «Отмена»: прерываем опрос и возвращаемся в меню."""
    was_cancel = callback.data == CB_CANCEL
    await state.clear()
    text = f"{CANCEL_DONE}\n\n{MAIN_MENU_TEXT}" if was_cancel else MAIN_MENU_TEXT
    await _safe_edit(callback, text, main_menu_kb())
    await callback.answer("Опрос отменён" if was_cancel else "")


@router.callback_query(F.data == CB_REQUEST)
async def cb_request(callback: CallbackQuery, state: FSMContext) -> None:
    """Кнопка «Оставить заявку» (с учётом паузы приёма заявок)."""
    if storage.is_paused():
        await _safe_edit(
            callback,
            "⏸ Приём заявок временно приостановлен. Напишите вопрос — передадим менеджеру.",
            back_to_menu_kb(),
        )
        await callback.answer("Приём заявок на паузе", show_alert=True)
        return
    await _start_survey(callback, state)
    await callback.answer()


# --- Диалог с AI ------------------------------------------------------------

async def _answer_with_ai(message: Message, bot: Bot) -> None:
    """
    Отвечает клиенту с помощью модели. Если AI не настроен или недоступен,
    пересылает вопрос менеджеру — клиент без ответа не остаётся.
    """
    user = message.from_user
    question = _clean_text(message.text, MAX_QUESTION_LEN)

    # Не текстовое сообщение (фото, голос) — сразу менеджеру.
    if message.text is None:
        await _forward_to_admins(bot, message, "не текстовое сообщение")
        await message.answer(FORWARDED_TEXT, reply_markup=ai_kb())
        return
    if not question:
        await message.answer(AI_INTRO, reply_markup=ai_kb())
        return

    # Сохраняем вопрос: он войдёт в историю диалога и в статистику токенов.
    storage.add_message(
        client_id=user.id,
        role=storage.ROLE_USER,
        content=question,
        tokens_in=ai.estimate_tokens(question),
    )

    if not ai.is_configured():
        await _forward_to_admins(bot, message, "AI не настроен")
        await message.answer(AI_OFF_TEXT, reply_markup=ai_kb())
        return

    messages = [{"role": storage.ROLE_SYSTEM, "content": prompts.build_system_prompt()}]
    messages += storage.history(user.id, settings.ai_history_limit)

    try:
        await bot.send_chat_action(chat_id=message.chat.id, action=ChatAction.TYPING)
        result = await ai.ask(messages)
    except ai.AIError as error:
        logger.warning("AI не ответил клиенту %s: %s", user.id, error)
        await _forward_to_admins(bot, message, "AI недоступен")
        await message.answer(AI_ERROR_TEXT, reply_markup=ai_kb())
        return

    storage.add_message(
        client_id=user.id,
        role=storage.ROLE_ASSISTANT,
        content=result.text,
        tokens_in=result.prompt_tokens,
        tokens_out=result.completion_tokens,
    )
    logger.info(
        "AI ответил клиенту %s: модель %s, %s токенов, ~%.4f $",
        user.id, result.model, result.total_tokens, result.cost_usd,
    )
    await message.answer(result.text, reply_markup=ai_kb())


# --- Пошаговый опрос заявки --------------------------------------------------

@router.message(LeadForm.name)
async def process_name(message: Message, state: FSMContext) -> None:
    """Шаг 1: имя клиента."""
    if message.contact is not None:
        await state.update_data(contact=_contact_from(message))
        await message.answer("Спасибо, номер сохранил. Теперь напишите, пожалуйста, имя.")
        return

    name = _clean_text(message.text, MAX_NAME_LEN)
    if name is None or len(name) < 2:
        await message.answer(
            "Напишите, пожалуйста, имя обычным текстом (например, «Иван»).",
            reply_markup=cancel_kb(),
        )
        return

    await state.update_data(name=name)
    await state.set_state(LeadForm.contact)
    await message.answer(ASK_CONTACT, reply_markup=phone_reply_kb())


@router.message(LeadForm.contact)
async def process_contact(message: Message, state: FSMContext) -> None:
    """Шаг 2: телефон, ник в Telegram или e-mail (в том числе кнопкой)."""
    contact = _contact_from(message) or _clean_text(message.text, MAX_CONTACT_LEN)
    if not contact:
        await message.answer(ASK_CONTACT, reply_markup=phone_reply_kb())
        return
    if not _is_valid_contact(contact):
        await message.answer(INVALID_CONTACT, reply_markup=phone_reply_kb())
        return

    await state.update_data(contact=contact)
    await state.set_state(LeadForm.task)
    await message.answer(ASK_TASK, reply_markup=cancel_kb())


@router.message(LeadForm.task)
async def process_task(message: Message, state: FSMContext) -> None:
    """Шаг 3: описание задачи."""
    if message.contact is not None:
        await state.update_data(contact=_contact_from(message))
        await message.answer("Спасибо, контакт обновил. Теперь опишите задачу.")
        return

    task = _clean_text(message.text, MAX_TASK_LEN)
    if not task:
        await message.answer(ASK_TASK_HINT, reply_markup=cancel_kb())
        return

    await state.update_data(task=task)
    await state.set_state(LeadForm.confirm)

    data = await state.get_data()
    await message.answer(
        _summary_text(data),
        reply_markup=summary_kb(bool(data.get("consent")), settings.policy_url),
    )


@router.callback_query(LeadForm.confirm, F.data == CB_CONSENT)
async def cb_consent(callback: CallbackQuery, state: FSMContext) -> None:
    """Согласие на обработку персональных данных (обязательно перед отправкой)."""
    await state.update_data(consent=True)
    data = await state.get_data()
    await _safe_edit(callback, _summary_text(data), summary_kb(True, settings.policy_url))
    await callback.answer("Согласие получено")


@router.callback_query(LeadForm.confirm, F.data == CB_RESTART)
async def cb_restart(callback: CallbackQuery, state: FSMContext) -> None:
    """Кнопка «Заполнить заново»."""
    await _start_survey(callback, state)
    await callback.answer("Начинаем заново")


@router.callback_query(LeadForm.confirm, F.data == CB_CONFIRM)
async def cb_confirm(callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
    """Отправляет заявку: сохраняет в базу и уведомляет всех администраторов."""
    data = await state.get_data()

    # 1) без согласия на обработку ПД отправлять нельзя
    if not data.get("consent"):
        await callback.answer(CONSENT_REQUIRED, show_alert=True)
        return

    # 2) анти-спам: не чаще одной заявки за COOLDOWN_MINUTES минут
    if settings.cooldown_minutes:
        last_at = storage.last_created_at(callback.from_user.id)
        if last_at and (dt.datetime.now() - last_at) < dt.timedelta(minutes=settings.cooldown_minutes):
            await state.clear()
            await _safe_edit(callback, COOLDOWN_TEXT, main_menu_kb())
            await callback.answer()
            return

    # 3) сохраняем заявку
    lead_id = storage.create_lead(
        client_id=callback.from_user.id,
        username=callback.from_user.username,
        name=data.get("name") or "—",
        contact=data.get("contact") or "—",
        task=data.get("task") or "—",
        source=data.get("source"),
    )
    lead = storage.get_lead(lead_id) or {
        "id": lead_id,
        "client_id": callback.from_user.id,
        "status": storage.STATUS_NEW,
        **data,
    }

    # 4) уведомляем администраторов
    delivered = await _notify_admins(bot, lead)
    await state.clear()

    if not delivered:
        await _safe_edit(callback, SEND_ERROR_TEXT, main_menu_kb())
        await callback.answer("Не удалось передать заявку", show_alert=True)
        return

    in_work_time, reason = is_working_time()
    thanks = THANKS_TEXT.format(lead_id=lead_id)
    if not in_work_time:
        thanks += f"\n\n⏰ Сейчас {reason} ({WORK_SCHEDULE}) — ответим в рабочее время."
    logger.info("Заявка #%s от клиента %s отправлена администраторам", lead_id, callback.from_user.id)
    await _safe_edit(callback, f"{thanks}\n\n{MAIN_MENU_TEXT}", main_menu_kb())
    await callback.answer("Заявка отправлена")


# --- Оценка работы клиентом (после «Завершить» у администратора) -------------

@router.callback_query(F.data.startswith(CB_RATING_PREFIX))
async def cb_rating(callback: CallbackQuery, bot: Bot) -> None:
    """Клиент ставит оценку 1..5 по завершённой заявке."""
    try:
        _, lead_id_raw, score_raw = callback.data.split(":")
        lead_id, score = int(lead_id_raw), int(score_raw)
    except ValueError:
        await callback.answer(STALE_BUTTON_TEXT, show_alert=True)
        return

    storage.set_rating(lead_id, score)
    await _safe_edit(callback, f"🙏 Спасибо за оценку: {score} ⭐ из 5!", None)
    await callback.answer("Спасибо!")

    for admin_id in settings.admin_ids:
        try:
            await bot.send_message(
                chat_id=admin_id,
                text=f"⭐ Клиент поставил {score}/5 по заявке #<code>{lead_id}</code>",
            )
        except TelegramAPIError:
            logger.warning("Не удалось сообщить об оценке администратору %s", admin_id)


# --- Сообщения клиента вне опроса (регистрируются ПОСЛЕДНИМИ) ----------------
# Важен порядок: эти catch-all обработчики должны стоять после всех шагов опроса,
# иначе текст на шаге заявки попадёт в AI.

@router.message(F.from_user.id.in_(set(settings.admin_ids)))
async def msg_from_admin(message: Message) -> None:
    """Сообщение от администратора вне его задач — подсказываем команды."""
    await message.answer(
        "🤖 Вы администратор. Список команд — /adminhelp.\n"
        "Заявки с кнопками приходят в этот чат, отсюда же можно ответить клиенту.\n\n"
        "Хотите посмотреть бота глазами клиента — нажмите /start."
    )


@router.message()
async def msg_unknown(message: Message, state: FSMContext, bot: Bot) -> None:
    """Любое сообщение вне опроса заявки: отвечает AI-консультант."""
    await state.clear()
    await _answer_with_ai(message, bot)

