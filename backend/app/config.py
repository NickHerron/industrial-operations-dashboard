"""Runtime configuration. Values come from the environment, never from secrets in git."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite:///" + str(BACKEND_DIR / "data" / "industrial_ops.db")
    plant_timezone: str = "America/Chicago"
    simulator_seed: int = 20261223
    simulator_tick_seconds: float = 2.0
    simulator_enabled: bool = True
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    history_days: int = 7

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
