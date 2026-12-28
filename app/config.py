from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    BOT_TOKEN: str = "TEST_TOKEN"
    ADMIN_IDS: str = ""
    WEBAPP_URL: str = "http://localhost:8080"

    PAYMENT_CARD: str = "2200 7001 2345 6789 (Т-Банк)"
    PAYMENT_SBP_PHONE: str = "+7 999 123-45-67"
    PAYMENT_SBP_BANK: str = "Т-Банк"
    SUPPORT_USERNAME: str = "support"
    GEMINI_API_KEY: str = ""

    HOST: str = "0.0.0.0"
    PORT: int = 8080
    DB_PATH: str = "shop.db"
    DEV_MODE: bool = False
    AUTO_TUNNEL: bool = False

    @property
    def admin_id_list(self) -> List[int]:
        result: List[int] = []
        for part in self.ADMIN_IDS.split(","):
            part = part.strip()
            if part.isdigit():
                result.append(int(part))
        return result


@lru_cache()
def get_settings() -> Settings:
    return Settings()
