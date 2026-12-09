from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Savant Agente IA"
    app_version: str = "0.1.0"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    app_debug: bool = False

    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_name: str = "savant_agente_ia"
    db_user: str = "root"
    db_password: SecretStr = SecretStr("")

    openai_api_key: SecretStr = SecretStr("")
    redis_url: str = "redis://127.0.0.1:6379/0"
    evolution_api_url: str = ""
    evolution_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
