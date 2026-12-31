from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from environment variables. No defaults, so a missing value stops the app."""

    database_url: str
    cache_url: str


@lru_cache
def get_settings() -> Settings:
    return Settings()
