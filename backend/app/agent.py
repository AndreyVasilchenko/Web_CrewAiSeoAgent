"""Оркестратор CrewAI-версии: план -> параллельные шаги -> финальное SEO-ядро.

События складываются в asyncio.Queue, откуда run_analysis читает их для
SSE-потока. Шаги CrewAI (блокирующие kickoffs) выполняются в пуле потоков
через asyncio.to_thread, параллельность ограничена семафором.
"""
import asyncio
import json
from typing import AsyncGenerator

from .config import get_settings
from .crew import get_llm, run_final_crew, run_planning_crew, run_step_crew
from .fetcher import fetch_page


def _sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


async def run_analysis(url: str) -> AsyncGenerator[str, None]:
    """Асинхронный генератор SSE-событий по мере выполнения анализа."""
    queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def driver():
        """Логика анализа; публикует события в очередь."""
        try:
            settings = get_settings()

            if "PLACEHOLDER" in settings.proxyapi_key or "ВСТАВЬТЕ" in settings.proxyapi_key:
                raise RuntimeError(
                    "Не задан API-ключ ProxyAPI. Впишите свой sk-ключ в файл .env (PROXYAPI_KEY=...)"
                    " и перезапустите приложение."
                )

            await queue.put(_sse({"type": "log", "message": f"🔗 Начинаю анализ: {url}"}))

            # 1. Скачиваем страницу своей рукой
            await queue.put(_sse({"type": "log", "message": "⬇️  Скачиваю страницу и извлекаю текст..."}))
            page_text = await fetch_page(url)
            if page_text:
                await queue.put(_sse({"type": "log", "message": f"✅ Страница получена ({len(page_text)} символов текста)"}))
            else:
                await queue.put(_sse({"type": "log", "message": "⚠️ Страницу скачать не удалось — команда будет работать по URL"}))

            # 2. PlanningCrew: агент-планировщик составляет план (5-6 шагов, JSON)
            await queue.put(_sse({"type": "log", "message": "🧠 PlanningCrew: планировщик составляет план..."}))
            llm = get_llm()
            steps = await asyncio.to_thread(run_planning_crew, url, llm)
            await queue.put(_sse({"type": "log", "message": f"📋 План готов: {len(steps)} шагов — готовлю специалистов"}))

            # 3. Для каждого шага — свой агент-специалист со своим Task.
            #    Блокирующие kickoff CrewAI уходят в пул потоков; семафор
            #    ограничивает одновременное число работающих агентов.
            results: list[dict | None] = [None] * len(steps)
            semaphore = asyncio.Semaphore(max(1, settings.parallel_steps))

            async def run_step_async(index: int, step: dict) -> None:
                title = step.get("title", f"Шаг {index}")
                async with semaphore:
                    await queue.put(_sse({
                        "type": "step_start", "index": index,
                        "total": len(steps), "title": f"Агент «SEO-специалист: {title}»",
                    }))
                    answer = await asyncio.to_thread(run_step_crew, step, url, page_text, llm)
                    results[index - 1] = answer
                    await queue.put(_sse({
                        "type": "step_done", "index": index,
                        "total": len(steps), "title": title, "text": answer["text"],
                    }))

            await asyncio.gather(*(run_step_async(i, s) for i, s in enumerate(steps, start=1)))

            # 4. FinalCrew: аудитор (ревью) -> редактор (SEO-ядро), по порядку шагов
            await queue.put(_sse({"type": "log", "message": "🧩 FinalCrew: аудитор проверяет отчёты, редактор собирает SEO-ядро..."}))
            final = await asyncio.to_thread(
                run_final_crew, url, [r for r in results if r is not None], llm
            )
            await queue.put(_sse({"type": "final", "text": final}))
        except Exception as exc:
            await queue.put(_sse({"type": "error", "message": str(exc)}))
        finally:
            await queue.put(None)  # сигнал «поток закончен»

    producer = asyncio.create_task(driver())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            yield item
    finally:
        if not producer.done():
            producer.cancel()
