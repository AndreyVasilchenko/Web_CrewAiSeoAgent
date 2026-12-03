@echo off
rem Локальный (без Docker) запуск CrewAI-агента «Разработка SEO-ядра» на порту 8002.
rem PYTHONPATH сбрасываем: системный D:\PythonLibs ломает venv.
rem Запуск из корня проекта: чтобы модуль «backend.app» и .env нашлись.
set PYTHONPATH=
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
    echo [run.bat] Создаю .venv и ставлю зависимости...
    runtime\python-3.12.16\python.exe -X utf8 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
)
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8002
