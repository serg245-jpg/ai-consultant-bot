"""FSM-состояния бота, вынесены отдельно, чтобы не было циклических импортов."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class LeadForm(StatesGroup):
    """Пошаговый опрос заявки (передача диалога менеджеру)."""

    name = State()      # ждём имя
    contact = State()   # ждём контакт (телефон, @ник, e-mail)
    task = State()      # ждём описание задачи
    confirm = State()   # сводка, согласие на обработку ПД, подтверждение


class AdminReply(StatesGroup):
    """Администратор пишет ответ клиенту."""

    text = State()


# Строковые имена состояний опроса — нужны для проверок в других модулях
SURVEY_STATES: frozenset[str] = frozenset(
    state.state
    for state in (LeadForm.name, LeadForm.contact, LeadForm.task, LeadForm.confirm)
)
