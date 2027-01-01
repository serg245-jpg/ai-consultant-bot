"""
Хранилище на SQLite (стандартная библиотека, без внешних зависимостей).

Файл базы `dialogs.db` создаётся рядом с проектом при первом запуске.
Хранится три вещи:
  * messages — история диалогов с AI (вход/выход токенов для статистики);
  * leads    — заявки, переданные менеджеру (статусы, оценка, выгрузка в CSV);
  * bot_state — состояние бота (например, пауза приёма заявок).
"""

from __future__ import annotations

import csv
import datetime as dt
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "dialogs.db"

# Роли сообщений в истории диалога
ROLE_USER = "user"
ROLE_ASSISTANT = "assistant"
ROLE_SYSTEM = "system"

# Статусы заявок
STATUS_NEW = "new"
STATUS_IN_WORK = "in_work"
STATUS_DONE = "done"
STATUS_REJECTED = "rejected"

STATUS_LABELS = {
    STATUS_NEW: "🆕 новая",
    STATUS_IN_WORK: "🛠 в работе",
    STATUS_DONE: "✅ выполнена",
    STATUS_REJECTED: "⛔ отклонена",
}

STATUS_ICONS = {
    STATUS_NEW: "🆕",
    STATUS_IN_WORK: "🛠",
    STATUS_DONE: "✅",
    STATUS_REJECTED: "⛔",
}

_connection: sqlite3.Connection | None = None


def connection() -> sqlite3.Connection:
    """Одно соединение на процесс (бот однопоточный по обработке апдейтов)."""
    global _connection
    if _connection is None:
        _connection = sqlite3.connect(DB_PATH, check_same_thread=False)
        _connection.row_factory = sqlite3.Row
    return _connection


def init_db() -> None:
    """Создаёт таблицы при первом запуске бота."""
    conn = connection()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            client_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            tokens_in INTEGER NOT NULL DEFAULT 0,
            tokens_out INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_messages_client ON messages(client_id);
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            client_id INTEGER NOT NULL,
            username TEXT,
            name TEXT NOT NULL,
            contact TEXT NOT NULL,
            task TEXT NOT NULL,
            source TEXT,
            status TEXT NOT NULL DEFAULT 'new',
            rating INTEGER,
            comment TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_leads_client ON leads(client_id);
        CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status);
        CREATE TABLE IF NOT EXISTS bot_state (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _now() -> str:
    """Время в формате, удобном для сортировки и сравнения строк."""
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _row(row: sqlite3.Row | None) -> dict | None:
    """sqlite3.Row -> обычный dict (или None)."""
    return dict(row) if row is not None else None


# --- История диалогов -------------------------------------------------------

def add_message(
    *,
    client_id: int,
    role: str,
    content: str,
    tokens_in: int = 0,
    tokens_out: int = 0,
) -> int:
    """Сохраняет сообщение диалога (user/assistant) и возвращает его номер."""
    conn = connection()
    cursor = conn.execute(
        """
        INSERT INTO messages (created_at, client_id, role, content, tokens_in, tokens_out)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (_now(), client_id, role, content, tokens_in, tokens_out),
    )
    conn.commit()
    return int(cursor.lastrowid)


def history(client_id: int, limit: int) -> list[dict]:
    """
    Последние сообщения диалога клиента (по возрастанию времени).
    Используется как контекст для модели — лимит экономит токены.
    """
    rows = connection().execute(
        """
        SELECT role, content FROM messages
        WHERE client_id = ? AND role IN ('user', 'assistant')
        ORDER BY id DESC LIMIT ?
        """,
        (client_id, limit),
    ).fetchall()
    # Разворачиваем в прямом порядке (старые -> новые)
    return [{"role": row["role"], "content": row["content"]} for row in reversed(rows)]


def clear_history(client_id: int) -> int:
    """Удаляет историю диалога клиента. Возвращает число удалённых сообщений."""
    conn = connection()
    cursor = conn.execute("DELETE FROM messages WHERE client_id = ?", (client_id,))
    conn.commit()
    return cursor.rowcount


def dialogue_count() -> int:
    """Сколько уникальных клиентов общались с AI."""
    return connection().execute(
        "SELECT COUNT(DISTINCT client_id) AS cnt FROM messages WHERE role IN ('user','assistant')"
    ).fetchone()["cnt"]


def message_totals() -> dict:
    """Суммарные метрики по сообщениям: количество, токены, ответы AI."""
    row = connection().execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN role = 'assistant' THEN 1 ELSE 0 END) AS ai_answers,
            COALESCE(SUM(tokens_in), 0) AS tokens_in,
            COALESCE(SUM(tokens_out), 0) AS tokens_out
        FROM messages
        """
    ).fetchone()
    today = dt.date.today().strftime("%Y-%m-%d 00:00:00")
    messages_today = connection().execute(
        "SELECT COUNT(*) AS cnt FROM messages WHERE created_at >= ?", (today,)
    ).fetchone()["cnt"]
    return {
        "total": row["total"] or 0,
        "ai_answers": row["ai_answers"] or 0,
        "tokens_in": row["tokens_in"] or 0,
        "tokens_out": row["tokens_out"] or 0,
        "today": messages_today,
    }


# --- Заявки менеджеру -------------------------------------------------------

def create_lead(
    *,
    client_id: int,
    username: str | None,
    name: str,
    contact: str,
    task: str,
    source: str | None = None,
) -> int:
    """Сохраняет новую заявку и возвращает её номер."""
    conn = connection()
    cursor = conn.execute(
        """
        INSERT INTO leads (created_at, client_id, username, name, contact, task, source, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (_now(), client_id, username, name, contact, task, source, STATUS_NEW),
    )
    conn.commit()
    return int(cursor.lastrowid)


def set_status(lead_id: int, status: str) -> bool:
    """Меняет статус заявки. True — если заявка найдена и обновлена."""
    conn = connection()
    cursor = conn.execute("UPDATE leads SET status = ? WHERE id = ?", (status, lead_id))
    conn.commit()
    return cursor.rowcount > 0


def set_rating(lead_id: int, rating: int) -> bool:
    """Сохраняет оценку клиента (1..5)."""
    conn = connection()
    cursor = conn.execute(
        "UPDATE leads SET rating = ? WHERE id = ?",
        (max(1, min(5, rating)), lead_id),
    )
    conn.commit()
    return cursor.rowcount > 0


def get_lead(lead_id: int) -> dict | None:
    """Заявка по номеру."""
    return _row(connection().execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone())


def last_lead(client_id: int) -> dict | None:
    """Последняя заявка клиента (используется для анти-спама)."""
    return _row(
        connection()
        .execute("SELECT * FROM leads WHERE client_id = ? ORDER BY id DESC LIMIT 1", (client_id,))
        .fetchone()
    )


def last_created_at(client_id: int) -> dt.datetime | None:
    """Когда клиент отправлял заявку в последний раз."""
    lead = last_lead(client_id)
    if not lead:
        return None
    try:
        return dt.datetime.strptime(lead["created_at"], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def list_leads(limit: int = 10, status: str | None = None) -> list[dict]:
    """Последние заявки (можно отфильтровать по статусу)."""
    conn = connection()
    if status:
        rows = conn.execute(
            "SELECT * FROM leads WHERE status = ? ORDER BY id DESC LIMIT ?", (status, limit)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM leads ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def find_leads(query: str, limit: int = 10) -> list[dict]:
    """Поиск заявок по номеру, имени, username, контакту или тексту задачи."""
    query = query.strip().lstrip("#")
    conn = connection()
    if query.isdigit():
        rows = conn.execute(
            "SELECT * FROM leads WHERE id = ? OR client_id = ? LIMIT ?",
            (int(query), int(query), limit),
        ).fetchall()
        if rows:
            return [dict(row) for row in rows]
    pattern = f"%{query}%"
    rows = conn.execute(
        """
        SELECT * FROM leads
        WHERE name LIKE ? OR contact LIKE ? OR username LIKE ? OR task LIKE ?
        ORDER BY id DESC LIMIT ?
        """,
        (pattern, pattern, pattern, pattern, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def status_counts() -> dict[str, int]:
    """Сколько заявок в каждом статусе."""
    rows = connection().execute("SELECT status, COUNT(*) AS cnt FROM leads GROUP BY status").fetchall()
    counts = {status: 0 for status in STATUS_LABELS}
    for row in rows:
        counts[row["status"]] = row["cnt"]
    return counts


def stats() -> dict:
    """Сводная статистика для команды /stats (заявки + диалоги с AI)."""
    conn = connection()
    total = conn.execute("SELECT COUNT(*) AS cnt FROM leads").fetchone()["cnt"]
    today = dt.date.today().strftime("%Y-%m-%d 00:00:00")
    week = (dt.date.today() - dt.timedelta(days=7)).strftime("%Y-%m-%d 00:00:00")
    today_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM leads WHERE created_at >= ?", (today,)
    ).fetchone()["cnt"]
    week_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM leads WHERE created_at >= ?", (week,)
    ).fetchone()["cnt"]
    avg_rating = conn.execute(
        "SELECT AVG(rating) AS avg FROM leads WHERE rating IS NOT NULL"
    ).fetchone()["avg"]
    clients = conn.execute("SELECT COUNT(DISTINCT client_id) AS cnt FROM leads").fetchone()["cnt"]
    sources = conn.execute(
        """
        SELECT COALESCE(NULLIF(source, ''), 'без источника') AS src, COUNT(*) AS cnt
        FROM leads GROUP BY src ORDER BY cnt DESC LIMIT 5
        """
    ).fetchall()
    return {
        "total": total,
        "today": today_count,
        "week": week_count,
        "clients": clients,
        "avg_rating": round(avg_rating, 2) if avg_rating else None,
        "by_status": status_counts(),
        "sources": [(row["src"], row["cnt"]) for row in sources],
    }


def unique_clients() -> list[dict]:
    """Все клиенты, которые когда-либо оставляли заявки (для рассылки)."""
    rows = connection().execute(
        """
        SELECT client_id, MAX(username) AS username, COUNT(*) AS cnt
        FROM leads GROUP BY client_id ORDER BY cnt DESC
        """
    ).fetchall()
    return [dict(row) for row in rows]


def export_csv(path: Path) -> tuple[Path, int]:
    """Выгружает все заявки в CSV (Excel-совместимый, с BOM)."""
    rows = connection().execute("SELECT * FROM leads ORDER BY id").fetchall()
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(
            ["id", "дата", "имя", "контакт", "задача", "источник", "статус", "оценка",
             "telegram_id", "username"]
        )
        for row in rows:
            writer.writerow([
                row["id"], row["created_at"], row["name"], row["contact"],
                row["task"].replace("\n", " "), row["source"] or "",
                STATUS_LABELS.get(row["status"], row["status"]), row["rating"] or "",
                row["client_id"], row["username"] or "",
            ])
    return path, len(rows)


# --- Состояние бота (например, пауза приёма заявок) --------------------------

def get_flag(name: str, default: str = "") -> str:
    """Значение флага из таблицы bot_state."""
    row = connection().execute("SELECT value FROM bot_state WHERE key = ?", (name,)).fetchone()
    return row["value"] if row else default


def set_flag(name: str, value: str) -> None:
    """Сохраняет флаг в таблицу bot_state."""
    conn = connection()
    conn.execute(
        "INSERT INTO bot_state (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (name, value),
    )
    conn.commit()


def is_paused() -> bool:
    """Приостановлен ли приём заявок (команда /pause)."""
    return get_flag("paused", "0") == "1"


def set_paused(value: bool) -> None:
    """Включает или выключает паузу приёма заявок."""
    set_flag("paused", "1" if value else "0")


def lead_card(lead: dict) -> str:
    """Карточка заявки для администратора (используется и при смене статуса)."""
    from html import escape

    username = f"@{escape(lead['username'])}" if lead.get("username") else "не указан"
    source = lead["source"] or "—"
    lines = [
        f"🆕 <b>Заявка #{lead['id']}</b>",
        f"🕒 {lead['created_at']}",
        "",
        f"👤 <b>Имя:</b> {escape(lead['name'])}",
        f"📞 <b>Контакт:</b> {escape(lead['contact'])}",
        f"📝 <b>Задача:</b> {escape(lead['task'])}",
        "",
        f"🆔 <b>Telegram ID:</b> <code>{lead['client_id']}</code>",
        f"🔗 <b>Username:</b> {username}",
        f"📍 <b>Источник:</b> {escape(source)}",
        f"📊 <b>Статус:</b> {STATUS_LABELS.get(lead['status'], lead['status'])}",
    ]
    if lead.get("rating"):
        lines.append(f"⭐ <b>Оценка клиента:</b> {lead['rating']}/5")
    return "\n".join(lines)

