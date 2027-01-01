"""
Административная часть бота: команды, статистика (включая расход токенов),
смена статуса заявки и ответ клиенту.

Этот роутер подключается к Dispatcher ПЕРВЫМ, чтобы сообщения администраторов
не попадали в клиентские обработчики.
"""

from __future__ import annotations

import html
import logging
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

import ai
import storage
from config import settings
from keyboards import (
    CB_LEAD_PREFIX,
    CB_REPLY_CANCEL,
    CB_REPLY_PREFIX,
    lead_kb,
    rating_kb,
    reply_cancel_kb,
)
from states import AdminReply

logger = logging.getLogger(__name__)
router = Router(name="admin")

EXPORT_PATH = Path(__file__).resolve().parent / "dialogs_export.csv"

ADMIN_HELP = (
    "🛠 <b>Команды администратора</b>\n\n"
    "/stats — статистика: диалоги, токены, стоимость, заявки\n"
    "/leads [N] — последние заявки (по умолчанию 5)\n"
    "/find запрос — поиск заявки по номеру, имени, контакту, задаче\n"
    "/export — выгрузить заявки в CSV (Excel)\n"
    "/broadcast текст — рассылка клиентам, оставившим заявку\n"
    "/pause, /resume — приостановить или возобновить приём заявок\n"
    "/myid — ваш Telegram ID\n\n"
    "Под каждой заявкой есть кнопки: «Взять в работу», «Завершить», «Отклонить» "
    "и «Ответить клиенту»."
)

ADMIN_ONLY = "Эта команда доступна только администратору."
REPLY_PROMPT = "✉️ Напишите ответ клиенту одним сообщением — я доставлю его в чат с клиентом."
REPLY_DONE = "✅ Ответ отправлен клиенту."
REPLY_FAIL = "⚠️ Не удалось отправить: клиент заблокировал бота или удалил переписку."

CLIENT_STATUS_TEXTS = {
    storage.STATUS_IN_WORK: "🛠 Ваша заявка #{lead_id} принята в работу. Скоро свяжемся!",
    storage.STATUS_DONE: (
        "✅ Ваша заявка #{lead_id} выполнена. Спасибо за обращение!\n\n"
        "Оцените, пожалуйста, нашу работу:"
    ),
    storage.STATUS_REJECTED: (
        "⛔ К сожалению, заявка #{lead_id} отклонена.\n"
        "Если это ошибка — просто напишите нам сообщением."
    ),
}


def _is_admin(user) -> bool:
    """Проверяет, что действие выполняет администратор из настроек."""
    return user is not None and settings.is_admin(user.id)


async def _notify_client(bot: Bot, client_id: int, text: str, reply_markup=None) -> bool:
    """Отправка сообщения клиенту с обработкой ошибок."""
    try:
        await bot.send_message(chat_id=client_id, text=text, reply_markup=reply_markup)
        return True
    except TelegramAPIError:
        logger.exception("Не удалось написать клиенту %s", client_id)
        return False


# --- Команды администратора --------------------------------------------------

@router.message(Command("adminhelp"))
async def cmd_admin_help(message: Message) -> None:
    """Список административных команд."""
    if not _is_admin(message.from_user):
        await message.answer(ADMIN_ONLY)
        return
    await message.answer(ADMIN_HELP)


@router.message(Command("stats"))
async def cmd_stats(message: Message) -> None:
    """Статистика: диалоги с AI, расход токенов и стоимость, заявки."""
    if not _is_admin(message.from_user):
        await message.answer(ADMIN_ONLY)
        return

    data = storage.stats()
    messages = storage.message_totals()
    cost = (
        messages["tokens_in"] / 1_000_000 * settings.ai_price_in
        + messages["tokens_out"] / 1_000_000 * settings.ai_price_out
    )
    if ai.is_demo():
        ai_status = "демо-режим (без модели)"
    elif ai.is_configured():
        ai_status = f"включён · {settings.ai_model}"
    else:
        ai_status = "выключен (нет ключа)"

    by_status = "\n".join(
        f"  {label}: <b>{data['by_status'].get(status, 0)}</b>"
        for status, label in storage.STATUS_LABELS.items()
    )
    sources = "\n".join(
        f"  {html.escape(name)} — {count}" for name, count in data["sources"]
    ) or "  —"
    rating = f"{data['avg_rating']} / 5" if data["avg_rating"] else "оценок пока нет"

    text = (
        "📊 <b>Статистика</b>\n\n"
        "<b>AI-консультант</b>\n"
        f"  Статус: {ai_status}\n"
        f"  Диалогов: <b>{storage.dialogue_count()}</b>\n"
        f"  Ответов AI: <b>{messages['ai_answers']}</b>\n"
        f"  Сообщений всего: <b>{messages['total']}</b> (сегодня {messages['today']})\n"
        f"  Токены: {messages['tokens_in']} in / {messages['tokens_out']} out\n"
        f"  Оценка расхода: <b>~${cost:.2f}</b>\n\n"
        "<b>Заявки менеджеру</b>\n"
        f"  Всего: <b>{data['total']}</b> (сегодня {data['today']}, за 7 дней {data['week']})\n"
        f"  Уникальных клиентов: <b>{data['clients']}</b>\n"
        f"{by_status}\n\n"
        f"<b>Источники</b>\n{sources}\n\n"
        f"Средняя оценка: {rating}"
    )
    if storage.is_paused():
        text += "\n\n⏸ Приём заявок на паузе — включить: /resume"
    await message.answer(text)


@router.message(Command("leads"))
async def cmd_leads(message: Message, command: CommandObject) -> None:
    """Список последних заявок: /leads 10."""
    if not _is_admin(message.from_user):
        await message.answer(ADMIN_ONLY)
        return

    limit = 5
    if command.args and command.args.strip().isdigit():
        limit = max(1, min(20, int(command.args.strip())))

    leads = storage.list_leads(limit)
    if not leads:
        await message.answer("Заявок пока нет.")
        return

    lines = [
        f"{storage.STATUS_ICONS.get(lead['status'], '•')} <b>#{lead['id']}</b> "
        f"{html.escape(lead['name'])} · {html.escape(lead['contact'])} · {lead['created_at'][:16]}"
        for lead in leads
    ]
    await message.answer(
        f"📋 <b>Последние заявки ({len(leads)})</b>\n\n"
        + "\n".join(lines)
        + "\n\nКарточка целиком: <code>/find 12</code>"
    )


@router.message(Command("find"))
async def cmd_find(message: Message, command: CommandObject) -> None:
    """Поиск заявок: /find 12, /find Иван, /find +79001112233."""
    if not _is_admin(message.from_user):
        await message.answer(ADMIN_ONLY)
        return

    query = (command.args or "").strip()
    if not query:
        await message.answer("Укажите, что искать: <code>/find Иван</code> или <code>/find 12</code>")
        return

    leads = storage.find_leads(query)
    if not leads:
        await message.answer(f"По запросу «{html.escape(query)}» ничего не найдено.")
        return

    for lead in leads:
        await message.answer(
            storage.lead_card(lead),
            reply_markup=lead_kb(lead["id"], lead["client_id"], lead["status"]),
        )


@router.message(Command("export"))
async def cmd_export(message: Message) -> None:
    """Выгрузка всех заявок в CSV-файл (открывается в Excel)."""
    if not _is_admin(message.from_user):
        await message.answer(ADMIN_ONLY)
        return

    path, count = storage.export_csv(EXPORT_PATH)
    if count == 0:
        await message.answer("Заявок пока нет — выгружать нечего.")
        return
    await message.answer_document(
        FSInputFile(path, filename="leads.csv"),
        caption=f"📄 Заявок в файле: {count}",
    )


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, command: CommandObject, bot: Bot) -> None:
    """Рассылка сообщения всем клиентам, которые когда-либо оставляли заявку."""
    if not _is_admin(message.from_user):
        await message.answer(ADMIN_ONLY)
        return

    text = (command.args or "").strip()
    if not text:
        await message.answer(
            "Напишите текст после команды, например:\n"
            "<code>/broadcast В апреле скидка 10% на поддержку</code>"
        )
        return

    clients = storage.unique_clients()
    if not clients:
        await message.answer("Пока нет клиентов для рассылки.")
        return

    sent = failed = 0
    for client in clients:
        try:
            await bot.send_message(chat_id=client["client_id"], text=text)
            sent += 1
        except TelegramAPIError:
            failed += 1
    await message.answer(
        f"📣 Рассылка завершена: доставлено <b>{sent}</b>, не доставлено <b>{failed}</b>."
    )


@router.message(Command("pause"))
async def cmd_pause(message: Message) -> None:
    """Временная приостановка приёма заявок (например, на время отпуска)."""
    if not _is_admin(message.from_user):
        await message.answer(ADMIN_ONLY)
        return
    storage.set_paused(True)
    await message.answer(
        "⏸ Приём заявок приостановлен.\n\n"
        "Клиенты вместо опроса увидят сообщение о паузе, а AI продолжит отвечать "
        "на вопросы. Включить обратно: /resume"
    )


@router.message(Command("resume"))
async def cmd_resume(message: Message) -> None:
    """Возобновление приёма заявок."""
    if not _is_admin(message.from_user):
        await message.answer(ADMIN_ONLY)
        return
    storage.set_paused(False)
    await message.answer("▶️ Приём заявок возобновлён.")


# --- Действия со заявкой (кнопки под карточкой) ------------------------------

@router.callback_query(F.data.startswith(CB_LEAD_PREFIX))
async def cb_lead_status(callback: CallbackQuery, bot: Bot) -> None:
    """Смена статуса заявки: в работе / завершена / отклонена."""
    if not _is_admin(callback.from_user):
        await callback.answer(ADMIN_ONLY, show_alert=True)
        return

    try:
        _, action, lead_id_raw = callback.data.split(":")
        lead_id = int(lead_id_raw)
    except ValueError:
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    if action not in (storage.STATUS_IN_WORK, storage.STATUS_DONE, storage.STATUS_REJECTED):
        await callback.answer("Неизвестное действие", show_alert=True)
        return

    lead = storage.get_lead(lead_id)
    if lead is None:
        await callback.answer("Заявка не найдена", show_alert=True)
        return

    storage.set_status(lead_id, action)
    lead["status"] = action

    # обновляем карточку прямо в чате администратора
    if callback.message is not None:
        try:
            await callback.message.edit_text(
                storage.lead_card(lead),
                reply_markup=lead_kb(lead_id, lead["client_id"], action),
            )
        except TelegramAPIError:
            logger.warning("Не удалось обновить карточку заявки #%s", lead_id)

    # уведомляем клиента (после «Завершить» — с просьбой оценить работу)
    client_text = CLIENT_STATUS_TEXTS[action].format(lead_id=lead_id)
    markup = rating_kb(lead_id) if action == storage.STATUS_DONE else None
    delivered = await _notify_client(bot, lead["client_id"], client_text, reply_markup=markup)

    logger.info("Заявка #%s -> %s (админ %s)", lead_id, action, callback.from_user.id)
    if not delivered:
        await callback.answer("Статус изменён, но клиенту не удалось написать", show_alert=True)
        return
    await callback.answer(f"Статус: {storage.STATUS_LABELS[action]}")


# --- Ответ клиенту -----------------------------------------------------------

@router.callback_query(F.data.startswith(CB_REPLY_PREFIX))
async def cb_reply(callback: CallbackQuery, state: FSMContext) -> None:
    """Кнопка «Ответить клиенту»: ждём текст ответа."""
    if not _is_admin(callback.from_user):
        await callback.answer(ADMIN_ONLY, show_alert=True)
        return

    client_id = int(callback.data.removeprefix(CB_REPLY_PREFIX))
    await state.clear()
    await state.set_state(AdminReply.text)
    await state.update_data(reply_to=client_id)
    if callback.message is not None:
        await callback.message.answer(REPLY_PROMPT, reply_markup=reply_cancel_kb())
    await callback.answer()


@router.callback_query(F.data == CB_REPLY_CANCEL)
async def cb_reply_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    """Отмена ответа клиенту."""
    if not _is_admin(callback.from_user):
        await callback.answer(ADMIN_ONLY, show_alert=True)
        return
    await state.clear()
    if callback.message is not None:
        await callback.message.answer("Ответ клиенту отменён.")
    await callback.answer("Отменено")


@router.message(AdminReply.text)
async def process_reply(message: Message, state: FSMContext, bot: Bot) -> None:
    """Отправляем написанный администратором текст клиенту."""
    if not _is_admin(message.from_user):
        await state.clear()
        return

    text = (message.text or "").strip()
    if not text:
        await message.answer("Отправьте ответ обычным текстом.")
        return

    data = await state.get_data()
    client_id = data.get("reply_to")
    await state.clear()

    if not client_id:
        await message.answer("Не понял, кому отвечать. Нажмите «Ответить клиенту» под заявкой.")
        return

    delivered = await _notify_client(
        bot,
        int(client_id),
        "💬 <b>Сообщение от менеджера:</b>\n\n" + html.escape(text),
    )
    if delivered:
        logger.info("Администратор ответил клиенту %s", client_id)
        await message.answer(REPLY_DONE)
    else:
        await message.answer(REPLY_FAIL)
