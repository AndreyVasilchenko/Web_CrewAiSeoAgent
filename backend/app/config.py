"""Конфигурация приложения: все секреты и настройки берём из .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    proxyapi_key: str = "sk-PLACEHOLDER"
    base_url: str = "https://api.proxyapi.ru/v1"
    model: str = "openai/gpt-6-luna"
    page_text_limit: int = 15000
    # Сколько шагов плана CrewAI выполняет одновременно
    parallel_steps: int = 3


@lru_cache
def get_settings() -> Settings:
    return Settings()
