# CLAUDE.md — память о проекте CrewAI SEO-агента

> Памятка для будущих сессий: что это за проект, как он устроен, какие грабли
> собраны по пути и в каком состоянии находится на 2026-12-03.

## Что это

Вторая версия продукта «Разработка SEO-ядра» — многоразовый «SEO-агент-команда»
на фреймворке **CrewAI 1.15.48**: пользователь вводит URL, команда агентов
(планировщик → исполнители шагов → аудитор + редактор) анализирует сайт и
собирает SEO-ядро. Первый проект этой же функциональности —
`D:\My_AI_Projects\Web_PsevdoSeoAgent` (чистый FastAPI, работает в Docker на
порте 8001) — служит референсом; оба проекта полностью работоспособны.

**Стек:** фронтенд `frontend/` (nginx:1.27-alpine + vanilla JS) и бэкенд
`backend/app/` (FastAPI, SSE) — раздельные контейнеры через `docker-compose.yml`,
сайт на **http://localhost:8002**. LLM — `openai/gpt-6-luna` через ProxyAPI
(`https://api.proxyapi.ru/v1`), ключ в `.env` (PROXYAPI_KEY).

**Git/GitHub (с 2026-12-03):** репозиторий на GitHub —
**https://github.com/AndreyVasilchenko/Web_CrewAiSeoAgent** (публичный,
ветка `master` → origin/master). Пушится через credential `manager`
(Windows Credential Manager, токен от GitHub Desktop/VS — его достаёт
`git credential fill`; API-создание реп на кириллице в body падало HTTP 400, ASCII работает).
История: `803c04e` — первый коммит (включая `runtime/` 71 Мб), `4135804` —
`.gitattributes` (LF для текста, CRLF для .bat). В репо попали CLAUDE.md и
ТЗ_CrewAi.txt; исключены `.env`, `.venv`. Сестринский проект первого «агента»:
https://github.com/AndreyVasilchenko/Web_PsevdoSeoAgent (коммит `b458579`,
там же `*.docx`, `seo-yadro-*.md`, `~$*` в .gitignore).

## Ключевые архитектурные решения (почему так)

- **Мультиагентность настоящая** (по требованию пользователя): не один
  промпт-обёртка, а три типа Crew в `backend/app/crew.py`:
  - `PlanningCrew` — агент «Тимлид команды SEO-аналитиков», план 5-6 шагов в JSON;
  - `ExecutionCrew ×N` — на **каждый шаг** свой специалист
    (`role=f"SEO-специалист «{title}»"`), роль/цель/бэкстори выводятся из
    заголовка шага плана;
  - `FinalCrew` — «Аудитор качества SEO-отчётов» → «Ведущий SEO-редактор»,
    цепочка через `context=[review_task]` (crew.py).
- **Параллельность шагов**: блокирующие `crew.kickoff()` уходят в
  `asyncio.to_thread`, параллельность — семафор `PARALLEL_STEPS=3`,
  запуск всех шагов через `asyncio.gather(...)`, результаты собираются по
  индексам (`results[index-1]`) — в `backend/app/agent.py`.
- **Бэкенд сам делает GET** страницы (httpx + BeautifulSoup → текст,
  лимит `PAGE_TEXT_LIMIT=15000`) и подставляет текст в промпты: ссылка модели
  «как есть» никогда не передаётся.
- `tracing=False` на всех трёх Crew: без этого CrewAI после каждого прогона
  выводит в консоль баннер «Execution trace» и вопрос «View trace? [y/N]»
  (self-timeout 20s). Оптимально выключено в коде, а не через env.
- Опции `OPT_OUT=1`, `LITELLM_LOG=ERROR` ставятся в `backend/app/main.py`
  **до импортов** crewai/litellm.
- Прогретые цифры: полный цикл books.toscrape.com ~ 2м07с-2м42с; финальный
  текст содержит обязательную markdown-таблицу (колонки Группа/Запросы/Намерение,
  группы ВЧ/СЧ/НЧ — требование прописано в FINAL_PROMPT в crew.py).

## Грабли на этой машине (важно не забыть)

1. **PYTHONPATH=D:\PythonLibs** глобально задан и ломает venv (numpy под
   cp314 перекрывает пакеты venv). `os.environ.pop` не чистит уже добавленные
   пути — поэтому `backend/app/crew.py` в самом начале вычищает пути из
   `sys.path`, а `run.bat` делает `set PYTHONPATH=` ДО запуска venv.
   pip с протёкшим PYTHONPATH пропускает установку пакетов — ставить в venv
   только с пустым PYTHONPATH.
2. **venv создан не системным Python**: CrewAI требует 3.10-3.13, системные
   бинарники 3.12 живут в `C:\Users\User\Documents\deepseek-harness\...`, где
   ОС запрещает им создавать файлы (WinError 5 — блок идёт по расположению
   exe). Решение: дистрибутив скопирован в `runtime/python-3.12.16/` внутри
   проекта, venv (.venv) сделан из него.
3. **Порты**: 8000 занят другим проектом пользователя (coin-flip-api),
   8001 — первый проект (Web_PsevdoSeoAgent), у этого проекта 8002.
   ЛОВУШКА Windows: uvicorn на `127.0.0.1:8002` и контейнер с публикацией
   `0.0.0.0:8002` могут жить одновременно, но трафик по 127.0.0.1 уходит
   в uvicorn — «внезапные 500» от бэкенда вместо nginx. Перед проверкой
   Docker-стека гасить локальный uvicorn.
4. **Git Bash /tmp невидим для Windows-python** — для разбора файлов с
   кириллицей использовать `cygpath -m /tmp`, PYTHONIOENCODING=utf-8 и
   `sys.stdin.reconfigure(encoding='utf-8')`. `docker compose exec` без `-T`
   может виснуть — читать логи через `docker logs`. В Playwright-браузере
   локальные 127.0.0.1/localhost недоступны изолированной средой, но
   LAN-IP (`http://192.168.1.106:8002`) работает; скриншоты из браузера
   не сохраняются на диск — проверять DOM-ом (evaluate/snapshot).

## Проверено и работает (2026-12-03)

- Docker-стек: `docker compose up -d --build`, backend healthy, nginx отдаёт
  index/css/js = 200, `/api/health` = 200 (через proxy).
- Полный прогон books.toscrape.com **через nginx-Docker-стек**: 2м22с, 6
  step_start/step_done (финалы приходили не по порядку 1,2,4,5,3,6 —
  параллельность), final 10 268 символов с таблицей.
- Прогон **через браузер Playwright** (по 192.168.1.106:8002): живой лог SSE,
  6 блоков шагов, HTML-таблица «Группа/Запросы/Намерение» (15 строк), кнопка
  «⬇️ Сохранить как .md» сгенерировала скачивание
  `seo-yadro-books.toscrape.com.md`.
- Планировщик после `tracing=False`: без промпта «View trace?» (смоук-тест,
  6 шагов).

## Порядок запуска

- Docker (основной): `cd D:\My_AI_Projects\Web_CrewAiSeoAgent; docker compose up -d --build` → http://localhost:8002
- Локально без Docker: `run.bat` (создаёт .venv из runtime/python-3.12.16 при
  первом запуске; uvicorn `backend.app.main:app` на 127.0.0.1:8002; FastAPI
  в dev-режиме отдаёт `frontend/static` сам — mount в `main.py`).
- Перезапуск после правок: `docker compose up -d --build backend`, после
  правки nginx.conf/статики — `docker compose restart frontend`.

**Проблема установки venv на 3.12** (WinError 5, протекание PYTHONPATH и т.п.)
решена полностью и оформлена в глобальном скилле **`venv-python-version-fix`**
(`D:\ClaudeCode\.claude\skills\venv-python-version-fix\SKILL.md`, вызывается
как `/venv-python-version-fix`) — при похожих симптомах в других проектах
использовать его, здесь не изобретать заново.

## Что ещё можно улучшить (не сделано)

- Зафиксировать версии в requirements (кроме crewai всё «latest»).
- README не запинал crewai==1.15.48 — просто упомянул; pin по желанию.
- «View trace?» предупреждение про примерный подсчёт токенов
  («approximate input token count») в логах остаётся — безвредное.
- В CrewAI-события трейсов можно добавить лог-вывод самих CrewAI-событий
  (task started/finished) в SSE-лог, если понадобится больше телеметрии.
