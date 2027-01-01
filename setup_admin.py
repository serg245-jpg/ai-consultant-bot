r"""
Помощник первичной настройки: узнаёт ваш Telegram ID и прописывает его в .env.

Как пользоваться:
  1. Откройте своего бота в Telegram и нажмите /start (это обязательно: без этого
     Telegram не разрешит боту написать вам первым).
  2. Запустите из корня проекта:
         .\.venv\Scripts\python.exe setup_admin.py
Скрипт заберёт обновления у Telegram, найдёт ID отправителя и заменит строку
ADMIN_IDS (или ADMIN_ID) в файле .env. Остальные строки не трогает.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
ENV_PATH = PROJECT_ROOT / ".env"
API_URL = "https://api.telegram.org/bot{token}/{method}"


def read_env() -> dict[str, str]:
    """Читает .env в простой словарь (без сторонних библиотек)."""
    data: dict[str, str] = {}
    if not ENV_PATH.exists():
        return data
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip()
    return data


def call_api(token: str, method: str, **params) -> dict:
    """Запрос к Telegram Bot API средствами стандартной библиотеки."""
    url = API_URL.format(token=token, method=method)
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def set_admin_id(admin_id: int) -> None:
    """Заменяет ADMIN_IDS/ADMIN_ID в .env, остальные строки оставляет как есть."""
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("ADMIN_IDS="):
            lines[index] = f"ADMIN_IDS={admin_id}"
            break
        if stripped.startswith("ADMIN_ID="):
            lines[index] = f"ADMIN_ID={admin_id}"
            break
    else:
        lines.append(f"ADMIN_IDS={admin_id}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    env = read_env()
    token = env.get("BOT_TOKEN", "")
    if not token or token.startswith("123456789:"):
        print("Сначала впишите настоящий BOT_TOKEN в файл .env")
        raise SystemExit(1)

    try:
        me = call_api(token, "getMe")["result"]
        updates = call_api(token, "getUpdates", timeout=0).get("result", [])
    except urllib.error.HTTPError as error:  # неверный токен и т.п.
        print(f"Telegram ответил ошибкой: {error.code} {error.reason}")
        raise SystemExit(1) from error
    except urllib.error.URLError as error:
        print(f"Нет связи с api.telegram.org: {error.reason}")
        raise SystemExit(1) from error

    print(f"Бот найден: {me.get('first_name')} (@{me.get('username')})")

    candidates: list[tuple[int, str, str]] = []
    for update in updates:
        message = update.get("message") or update.get("edited_message") or {}
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        if chat.get("type") == "private" and sender.get("id") and not sender.get("is_bot"):
            candidates.append((sender["id"], sender.get("username") or "", message.get("text") or ""))

    if not candidates:
        print("Сообщений от людей пока нет.")
        print("Откройте бота в Telegram, нажмите /start и запустите этот скрипт снова.")
        raise SystemExit(0)

    admin_id, username, text = candidates[-1]  # самое свежее сообщение
    set_admin_id(admin_id)
    who = f" (@{username})" if username else ""
    print(f"ADMIN_IDS записан в .env: {admin_id}{who}")
    print(f"Последнее сообщение от него: {text!r}")
    print("Готово. Запускайте бота: .\\.venv\\Scripts\\python.exe main.py")


if __name__ == "__main__":
    main()
