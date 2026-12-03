"""Скачивание страницы и извлечение текста из HTML.

CrewAI-агенты не ходят в интернет сами — бэкенд всегда делает GET-запрос
и подставляет текст страницы в задачи команды.
"""
import re
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from .config import get_settings

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    )
}


def normalize_url(raw: str) -> str | None:
    """Приводит ввод пользователя к валидному http(s)-URL или возвращает None."""
    url = raw.strip()
    if not url:
        return None
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    parsed = urlparse(url)
    if not parsed.netloc or "." not in parsed.netloc:
        return None
    return url


def extract_text(html: str) -> str:
    """Достаёт видимый текст из HTML, отбрасывая скрипты, стили и разметку."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "template", "svg", "iframe"]):
        tag.decompose()

    title = soup.title.get_text(strip=True) if soup.title else ""
    body = soup.get_text("\n", strip=True)
    body = re.sub(r"\n{3,}", "\n\n", body)

    limit = get_settings().page_text_limit
    if len(body) > limit:
        body = body[:limit] + "\n\n[... текст страницы обрезан ...]"
    return (f"Заголовок страницы (title): {title}\n\n" + body) if title else body


async def fetch_page(url: str) -> str | None:
    """GET-запрос к странице; возвращает извлечённый текст или None при ошибке."""
    try:
        async with httpx.AsyncClient(
            headers=_HEADERS, follow_redirects=True, timeout=httpx.Timeout(20.0)
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            return extract_text(response.text)
    except Exception as exc:
        print(f"[fetcher] Не удалось скачать {url}: {exc}")
        return None
