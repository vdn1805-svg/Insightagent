"""Application settings, loaded from environment variables or backend/.env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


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
