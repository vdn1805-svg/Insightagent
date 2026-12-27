"""Connects to the LLM chosen in .env."""

import math

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from app.config import Settings

DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-120b",
    "gemini": "gemini-flash-latest",
}
TIMEOUT_SECONDS = 60


class LLMError(Exception):
    """The LLM could not be reached or is not set up."""


def get_llm(settings: Settings) -> BaseChatModel:
    """Create the chat model for the chosen provider."""
    provider = settings.llm_provider
    key = settings.active_api_key()
    if not key.get_secret_value():
        raise LLMError(f"{provider.upper()}_API_KEY is empty. Add your key to .env.")

    model = settings.llm_model or DEFAULT_MODELS[provider]
    # temperature=0 gives the most consistent answers, which is best for SQL.
    options = {
        "model": model,
        "api_key": key,
        "temperature": 0,
        "timeout": TIMEOUT_SECONDS,
        "max_retries": 2,
    }
    if provider == "groq":
        return ChatGroq(**options)
    return ChatGoogleGenerativeAI(**options)


def ask_llm(llm: BaseChatModel, messages: list[BaseMessage]) -> str:
    """Send messages to the LLM and return its reply as text."""
    try:
        return llm.invoke(messages).text.strip()
    except Exception as error:  # each provider has its own error classes
        raise LLMError(_friendly_message(error)) from error


def _friendly_message(error: Exception) -> str:
    """Explain the common failures without exposing request details."""
    status = getattr(error, "status_code", None)
    if status in (401, 403):
        return "The LLM provider rejected the API key. Check it in .env."
    if status == 404:
        return "The LLM model was not found. Check LLM_MODEL in .env."
    if status in (413, 429):
        return f"The LLM usage limit was reached. Try again {_waiting_time(error)}."
    return f"The LLM request failed ({type(error).__name__})."


def _waiting_time(error: Exception) -> str:
    """Read from the reply how long to wait. Free plans also have daily limits."""
    headers = getattr(getattr(error, "response", None), "headers", {})
    try:
        minutes = math.ceil(float(headers["retry-after"]) / 60)
    except (KeyError, TypeError, ValueError):
        return "later"
    return "in a minute" if minutes <= 1 else f"in about {minutes} minutes"
