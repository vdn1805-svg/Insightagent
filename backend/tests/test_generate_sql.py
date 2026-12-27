"""Tests for generate_sql. They use a fake LLM: no API key, no cost."""

import pytest
from langchain_core.language_models import FakeListChatModel

from app.agent.llm import LLMError, get_llm
from app.agent.nodes import CannotAnswerError, generate_sql
from app.agent.prompts import format_schema
from app.config import Settings
from app.db import TableInfo

ARTIST = TableInfo(
    name="Artist",
    columns={"ArtistId": "INTEGER", "Name": "TEXT"},
    foreign_keys=[],
    sample_rows=[{"ArtistId": 1, "Name": "AC/DC"}, {"ArtistId": 2, "Name": None}],
)


@pytest.mark.parametrize(
    "reply",
    [
        "SELECT Name FROM Artist",
        "  SELECT Name FROM Artist\n",
        "```sql\nSELECT Name FROM Artist\n```",
        "```\nSELECT Name FROM Artist\n```",
        "Here is the query:\n```sql\nSELECT Name FROM Artist\n```\nEnjoy!",
    ],
)
def test_returns_only_the_sql(reply: str) -> None:
    llm = FakeListChatModel(responses=[reply])
    assert generate_sql("List artists", [ARTIST], llm) == "SELECT Name FROM Artist"


def test_explains_when_the_data_is_missing() -> None:
    llm = FakeListChatModel(responses=["CANNOT_ANSWER: There is no weather data."])
    with pytest.raises(CannotAnswerError, match="^There is no weather data.$"):
        generate_sql("Will it rain?", [ARTIST], llm)


def test_schema_text_has_what_the_llm_needs() -> None:
    text = format_schema([ARTIST])
    assert "Table: Artist" in text
    assert "ArtistId INTEGER, Name TEXT" in text
    assert "1 | AC/DC" in text
    assert "2 | NULL" in text


def test_missing_key_gives_a_clear_error() -> None:
    settings = Settings(_env_file=None, llm_provider="groq", groq_api_key="")
    with pytest.raises(LLMError, match="GROQ_API_KEY is empty"):
        get_llm(settings)


def test_uploaded_tables_are_marked_and_come_first() -> None:
    orders = TableInfo("orders", {"amount": "INTEGER"}, [], [{"amount": 5}], 8263)
    text = format_schema([ARTIST, orders])
    assert text.startswith("Table: orders (uploaded by the user, 8,263 rows)")
    assert "Table: Artist (sample data, 0 rows)" in text
