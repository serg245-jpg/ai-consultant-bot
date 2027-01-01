@echo off
rem Запуск AI-бота на компьютере с Windows.
rem Двойной клик по этому файлу: создаёт окружение .venv (если его нет),
rem ставит зависимости и запускает бота. Окно не закрывайте — бот работает,
rem пока оно открыто. Остановить: Ctrl+C или закрыть окно.

cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
    echo Создаю виртуальное окружение...
    python -m venv .venv
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

echo Запускаю бота...
".venv\Scripts\python.exe" main.py

echo.
echo Бот остановлен. Нажмите любую клавишу, чтобы закрыть окно.
pause >nul
