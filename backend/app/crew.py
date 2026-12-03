"""Команда CrewAI: разные агенты, каждому — свои задания (Task).

Структура команды:
  1) PlanningCrew   — планировщик составляет план (5-6 шагов, JSON)
  2) ExecutionCrew  — на КАЖДЫЙ шаг создаётся свой агент-специалист
                      со своей ролью и своим Task; шаги выполняются параллельно
  3) FinalCrew      — последовательный crew из двух агентов:
                      аудитор (Task: ревью промежуточных результатов) ->
                      редактор (Task: сборка SEO-ядра, с учётом ревью)

Все kickoffs блокирующие, поэтому клиентский код вызывает их через asyncio.to_thread.
"""
import json
import os
import re
import sys

# Глобальный PYTHONPATH (D:\PythonLibs с пакетами под другой мажорный Python)
# протекает в venv: пути уже добавлены в sys.path при старте процесса, поэтому
# убираем их оттуда (и из окружения — чтобы не уйти дочерним процессам).
_pythonpath = os.environ.get("PYTHONPATH", "")
if _pythonpath:
    for part in _pythonpath.split(os.pathsep):
        part = part.strip()
        if part:
            while part in sys.path:
                sys.path.remove(part)
    os.environ.pop("PYTHONPATH", None)

from crewai import Agent, Crew, LLM, Process, Task  # noqa: E402

from .config import get_settings  # noqa: E402


def get_llm() -> LLM:
    """LLM через ProxyAPI: OpenAI-совместимый адрес + модель из .env."""
    settings = get_settings()
    return LLM(
        model=settings.model,
        api_key=settings.proxyapi_key,
        base_url=settings.base_url,
        temperature=0.4,
    )


def parse_plan(raw: str) -> list[dict]:
    """Достаёт из плана список шагов: [{"title", "prompt"}].

    Терпим к лишнему тексту вокруг JSON и к markdown-обёртке ```json ... ```.
    """
    match = re.search(r"[\[{]", raw)
    if not match:
        raise ValueError("Планировщик не вернул JSON с планом")
    snippet = raw[match.start():]
    end = max(snippet.rfind("]"), snippet.rfind("}"))
    snippet = snippet[: end + 1]

    def to_step(item) -> dict:
        if isinstance(item, str):
            return {"title": item[:60], "prompt": item}
        return {
            "title": item.get("title") or item.get("step") or item.get("prompt", "")[:60],
            "prompt": item.get("prompt") or item.get("description") or str(item),
        }

    data = json.loads(snippet)
    steps = data.get("steps") if isinstance(data, dict) else data
    if not isinstance(steps, list) or not steps:
        raise ValueError("В JSON-плане нет списка шагов")
    return [to_step(item) for item in steps]


def _kickoff(crew: Crew) -> str:
    result = crew.kickoff()
    if not result or not result.raw:
        raise RuntimeError("Crew вернул пустой результат")
    return str(result.raw)


# === 1. Планировщик =========================================================

PLANNER_ROLE = "Тимлид команды SEO-аналитиков"
PLANNER_GOAL = (
    "Составить пошаговый план анализа сайта (5-6 шагов), где каждый шаг — "
    "самодостаточный промпт для отдельного аналитика"
)
PLANNER_BACKSTORY = (
    "Опытный SEO-специалист, руководит аудитами сайтов: разлагает задачу "
    "«проанализировать сайт и собрать SEO-ядро» на понятные шаги и ставит "
    "их в работу команде специалистов."
)

PLAN_PROMPT = (
    "Составь пошаговый план (5-6 шагов) для анализа сайта по ссылке и генерации SEO-ядра. "
    "Верни результат в JSON, каждый шаг — отдельный промпт.\n\n"
    "Формат ответа — строго JSON без пояснений:\n"
    '{{"steps": [{{"title": "краткое название шага", "prompt": "полный текст промпта '
    'для этого шага"}}, ...]}}\n\n'
    "Сайт для анализа: {url}"
)

PLAN_EXPECTED = (
    'Только JSON вида {"steps": [{"title": ..., "prompt": ...}, ...]} '
    "без markdown-обёрток и пояснений"
)


def run_planning_crew(url: str, llm: LLM) -> list[dict]:
    """PlanningCrew: агент-планировщик + задача «составить план»."""
    planner = Agent(
        role=PLANNER_ROLE,
        goal=PLANNER_GOAL,
        backstory=PLANNER_BACKSTORY,
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )
    task = Task(
        description=PLAN_PROMPT.format(url=url),
        expected_output=PLAN_EXPECTED,
        agent=planner,
    )
    crew = Crew(
        name="PlanningCrew",
        agents=[planner],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
        tracing=False,  # не собираем трейсы и не показываем промпт «View trace?»
    )
    return parse_plan(_kickoff(crew))


# === 2. Исполнители шагов ====================================================

# Базовая предыстория специалиста; конкретика подставляется по шагу плана
EXECUTOR_BACKSTORY_TMPL = (
    "Профессиональный SEO-аналитик, работает в команде над одним проектом. "
    "Личный профиль: «{title}». Не выдумывает факты, которых нет в данных "
    "страницы, пишет по-русски кратко и конкретно."
)

EXECUTOR_EXPECTED = "Подробный отчёт по своему шагу анализа на русском языке."


def step_with_context(step_prompt: str, url: str, page_text: str | None) -> str:
    """Собирает задачу шага: промпт шага + URL + (при наличии) текст страницы."""
    parts = [step_prompt, f"\n\nURL сайта для анализа: {url}"]
    if page_text:
        parts.append("\n\n=== Текст страницы (извлечён из HTML) ===\n" + page_text)
    else:
        parts.append(
            "\n\n(Текст страницы недоступен: автоматический запрос к сайту не удался. "
            "Полагайся на свои знания о домене и делай аккуратные предположения.)"
        )
    return "".join(parts)


def run_step_crew(step: dict, url: str, page_text: str | None, llm: LLM) -> dict:
    """ExecutionCrew для одного шага: свой агент-специалист + свой Task.

    У каждого шага — свой агент: роль, цель и предыстория формируются
    из заголовка шага плана, а не из общего шаблона.
    """
    title = (step.get("title") or "Анализ сайта").strip()
    prompt = step.get("prompt", "")

    specialist = Agent(
        role=f"SEO-специалист «{title}»",
        goal=f"Полностью и качественно выполнить шаг анализа «{title}» для сайта {url}",
        backstory=EXECUTOR_BACKSTORY_TMPL.format(title=title),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )
    task = Task(
        description=step_with_context(prompt, url, page_text),
        expected_output=EXECUTOR_EXPECTED,
        agent=specialist,
    )
    crew = Crew(
        name=f"ExecutionCrew: {title}",
        agents=[specialist],
        tasks=[task],
        process=Process.sequential,
        verbose=False,
        tracing=False,
    )
    return {"title": title, "text": _kickoff(crew)}


# === 3. Финальная команда: аудитор -> редактор ==============================

REVIEWER_ROLE = "Аудитор качества SEO-отчётов"
REVIEWER_GOAL = "Найти пробелы, противоречия и недостоверные утверждения в отчётах команды"
REVIEWER_BACKSTORY = (
    "Привередливый QA-аудитор: перечитывает отчёты остальных, отмечает, где данные "
    "не подтверждают выводы, где пробелы и что стоит перепроверить перед публикацией."
)
REVIEWER_EXPECTED = (
    "Краткий список замечаний к отчётам (нумерованный, по пунктам; "
    "если проблем нет — фраза «Существенных проблем нет»)."
)

EDITOR_ROLE = "Ведущий SEO-редактор"
EDITOR_GOAL = "Собрать из промежуточных результатов финальное SEO-ядро"
EDITOR_BACKSTORY = (
    "Ведущий SEO-редактор: сводит отчёты команды в итоговый документ, "
    "учитывает замечания аудитора, не теряет деталей и не добавляет "
    "ложных утверждений."
)
EDITOR_EXPECTED = (
    "Итоговое SEO-ядро в markdown: таблица запросов, структура, "
    "метаданные, рекомендации."
)

FINAL_PROMPT = (
    "Ниже — промежуточные результаты пошагового анализа сайта {url}, а затем — "
    "замечания аудитора качества.\n"
    "Собери из них финальное SEO-ядро:\n"
    "1. Список ключевых запросов — оформи ОБЯЗАТЕЛЬНО как markdown-таблицу с колонками "
    "«Группа» (ВЧ/СЧ/НЧ), «Запросы» и «Намерение»;\n"
    "2. Рекомендуемая структура страницы под эти запросы;\n"
    "3. Рекомендации по title, description и заголовкам H1-H3;\n"
    "4. Краткие рекомендации по контенту и внутренней оптимизации.\n"
    "Замечания аудитора учитывай, если они справедливы.\n\n"
    "{results}"
)


def run_final_crew(url: str, results: list[dict], llm: LLM) -> str:
    """FinalCrew: последовательно ревью -> сборка; аудитору доступен контекст,
    редактору — контекст ревью."""
    joined = "\n\n".join(
        f"### Промежуточный результат {i}: {r['title']}\n{r['text']}"
        for i, r in enumerate(results, start=1)
    )

    reviewer = Agent(
        role=REVIEWER_ROLE,
        goal=REVIEWER_GOAL,
        backstory=REVIEWER_BACKSTORY,
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )
    editor = Agent(
        role=EDITOR_ROLE,
        goal=EDITOR_GOAL,
        backstory=EDITOR_BACKSTORY,
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    review_task = Task(
        description=(
            "Проанализируй промежуточные результаты анализа сайта "
            f"{url}. Укажи, какие выводы не подкреплены данными, где пробелы "
            "и противоречия, чего не хватает для полноценного SEO-ядра."
        ),
        expected_output=REVIEWER_EXPECTED,
        agent=reviewer,
        context=None,
    )
    edit_task = Task(
        description=FINAL_PROMPT.format(url=url, results=joined),
        expected_output=EDITOR_EXPECTED,
        agent=editor,
        context=[review_task],  # редактор видит результат ревью
    )

    crew = Crew(
        name="FinalCrew",
        agents=[reviewer, editor],
        tasks=[review_task, edit_task],
        process=Process.sequential,
        verbose=False,
        tracing=False,
    )
    return _kickoff(crew)
