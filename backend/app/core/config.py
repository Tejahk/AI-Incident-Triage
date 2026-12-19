from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    db_host: str = "127.0.0.1"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = "triage"
    db_user: str = "triage"
    db_password: SecretStr = SecretStr("")
    telemetry_real_token: SecretStr = SecretStr("")
    telemetry_simulated_token: SecretStr = SecretStr("")


@lru_cache
def get_settings() -> Settings:
    return Settings()
