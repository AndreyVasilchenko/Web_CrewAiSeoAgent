"""Точка входа FastAPI: только API (SSE-поток анализа).

Фронтенд живёт отдельно в ../frontend и раздаётся nginx-контейнером
(docker compose). В локальном dev-режиме (run.bat) FastAPI на ходу
подхватывает ../frontend/static, чтобы приложение открывалось без Docker.
"""
import os

# Отключаем телеметрию CrewAI и лишние логи litellm — до их импортов
os.environ.setdefault("OPT_OUT", "1")
os.environ.setdefault("LITELLM_LOG", "ERROR")

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent import run_analysis
from .fetcher import normalize_url

app = FastAPI(title="CrewAI-агент: разработка SEO-ядра")

# Локальный dev-режим: рядом лежит фронтенд (<корень>/frontend/static).
# В контейнере его нет — статику отдаёт nginx, бэкенд остаётся API-only.
DEV_STATIC_DIR = Path(__file__).resolve().parents[2] / "frontend" / "static"
if DEV_STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=DEV_STATIC_DIR), name="static")


class AnalyzeRequest(BaseModel):
    url: str


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.post("/api/analyze")
async def analyze(body: AnalyzeRequest):
    url = normalize_url(body.url)
    if not url:
        raise HTTPException(status_code=400, detail="Укажите корректную ссылку на сайт")

    return StreamingResponse(
        run_analysis(url),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/")
async def index():
    if DEV_STATIC_DIR.is_dir():
        return FileResponse(DEV_STATIC_DIR / "index.html")
    raise HTTPException(status_code=404, detail="Фронтенд отдаётся nginx-контейнером")
