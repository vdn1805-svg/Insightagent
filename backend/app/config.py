"""Application settings, loaded from environment variables or backend/.env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
MIN_PASSWORD_LENGTH = 12


class Settings(BaseSettings):
    """All values that can change without editing code."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: Literal["groq", "gemini"] = "groq"
    llm_model: str = ""  # empty means the default model for the provider
    groq_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")

    # Only for putting the app online, see app/online.py
    app_password: SecretStr = SecretStr("")  # empty means no password
    max_questions_per_day: int = Field(default=0, ge=0)  # 0 means no limit
    demo_mode: bool = False

    @field_validator("app_password")
    @classmethod
    def _long_enough(cls, value: SecretStr) -> SecretStr:
        if 0 < len(value.get_secret_value()) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
        return value

    def active_api_key(self) -> SecretStr:
        """Return the API key that belongs to the chosen provider."""
        if self.llm_provider == "groq":
            return self.groq_api_key
        return self.gemini_api_key


@lru_cache
def get_settings() -> Settings:
    """Load the settings once and reuse them everywhere."""
    return Settings()


if __name__ == "__main__":
    settings = get_settings()
    has_key = bool(settings.active_api_key().get_secret_value())
    print(f"LLM provider: {settings.llm_provider}")
    print(f"API key set:  {'yes' if has_key else 'no'}")
