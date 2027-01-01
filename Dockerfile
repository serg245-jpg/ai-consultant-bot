# Образ для запуска бота на сервере, в Docker, Railway/Render или локально.
# Секреты (BOT_TOKEN, ADMIN_IDS, DEEPSEEK_API_KEY) передаются переменными
# окружения либо через файл .env — внутрь образа они не попадают.

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Сначала зависимости: так Docker кэширует слой и пересборка идёт быстрее
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Затем код проекта
COPY . .

# Long polling: бот сам опрашивает Telegram, домен и вебхук не нужны
CMD ["python", "main.py"]
