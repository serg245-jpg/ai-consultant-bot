# Запуск AI-бота 24/7

Бот работает на long polling: домен и вебхук не нужны, достаточно исходящего
интернета. Ключ DeepSeek API и токен Telegram бот берёт из `.env`.

Один токен — один запущенный процесс: вторая копия получит ошибку
`terminated by other getUpdates request`.

## Вариант 1. Свой компьютер (Windows)

1. Скопируйте `.env.example` в `.env` и заполните `BOT_TOKEN`, `ADMIN_IDS`,
   `DEEPSEEK_API_KEY`.
2. Двойной клик по `deploy\run_bot.bat` — окружение и зависимости поставятся сами.

Бот работает, пока открыто окно. Для автозапуска добавьте `run_bot.bat`
в «Планировщик заданий» Windows (триггер «При входе в систему»).

## Вариант 2. VPS с Ubuntu (systemd)

```bash
sudo apt update && sudo apt install -y python3-venv python3-pip git
sudo mkdir -p /opt/ai-consultant-bot && cd /opt/ai-consultant-bot
# скопируйте файлы проекта и создайте .env с секретами
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

Создайте `/etc/systemd/system/ai-consultant-bot.service`:

```ini
[Unit]
Description=AI consultant Telegram bot
After=network-online.target

[Service]
WorkingDirectory=/opt/ai-consultant-bot
ExecStart=/opt/ai-consultant-bot/.venv/bin/python main.py
Restart=always
RestartSec=10
User=ubuntu

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ai-consultant-bot
sudo journalctl -u ai-consultant-bot -f   # логи
```

## Вариант 3. Docker

```bash
docker build -t ai-consultant-bot .
docker run -d --name ai-consultant-bot --env-file .env --restart unless-stopped ai-consultant-bot
```

## Проверка

* В логе появилось `Бот запущен` — бот слушает Telegram.
* Напишите боту любой вопрос — AI отвечает; в разделе «Оставить заявку» проходит опрос.
* Администратору команда `/stats` покажет число диалогов, токенов и оценку стоимости.
