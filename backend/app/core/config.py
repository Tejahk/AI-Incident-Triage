from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    db_host: str = "127.0.0.1"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = "triage"
    db_user: str = "triage"
    db_password: SecretStr = SecretStr("")
    db_pool_size: int = Field(default=8, ge=1, le=64)
    ingest_concurrency: int = Field(default=16, ge=1, le=128)
    ingest_rate_per_second: int = Field(default=100, ge=1, le=100000)
    queue_max_jobs: int = Field(default=5000, ge=1)
    queue_max_events: int = Field(default=20000, ge=1)
    queue_max_bytes: int = Field(default=67108864, ge=1024)
    worker_max_attempts: int = Field(default=5, ge=1, le=20)
    ops_real_token: SecretStr = SecretStr("")
    ops_simulated_token: SecretStr = SecretStr("")
    ai_provider: Literal["disabled", "mock", "openai"] = "disabled"
    ai_model: str = Field(default="gpt-4.1-mini", pattern=r"^[A-Za-z0-9._:-]{1,100}$")
    ai_api_key: SecretStr = SecretStr("")
    ai_allow_real: bool = False
    ai_timeout_seconds: float = Field(default=15, ge=1, le=20)
    telemetry_real_token: SecretStr = SecretStr("")
    telemetry_simulated_token: SecretStr = SecretStr("")


@lru_cache
def get_settings() -> Settings:
    return Settings()
