"""Tests for the agent on a database with many tables, with a fake LLM and search."""

from pathlib import Path

import pytest
from langchain_core.language_models import FakeListChatModel
from sqlalchemy import Engine

from app.agent.graph import ask
from app.agent.nodes import CannotAnswerError
from app.agent.table_search import MORE_TABLES, choose_tables
from app.db import get_readonly_engine, get_schema
from samples.make_big_company import make_database

ROUTE = '{"path": "sql"}'
ANSWER = '{"summary": "Done.", "chart_type": "table"}'
COUNT_BRANDS = "SELECT COUNT(*) AS n FROM brands"
MISSING = "CANNOT_ANSWER: a table with brands"


class FakeIndex:
    """Finds the budgets first, and the brands only when asked for more tables."""

    def __init__(self) -> None:
        self.questions: list[str] = []

    def update(self, tables: list) -> list[str]:
        return []

    def search(self, question: str, count: int) -> list[tuple[str, float]]:
        self.questions.append(question)
        names = ["budgets", "brands"] if count == MORE_TABLES else ["budgets"]
        return [(name, 0.5) for name in names]


class BrokenIndex(FakeIndex):
    def search(self, question: str, count: int) -> list[tuple[str, float]]:
        raise OSError("The search model could not be downloaded.")


class RecordingLLM(FakeListChatModel):
    """A fake LLM that remembers everything it was sent."""

    seen: list[str] = []

    def _call(self, messages, *args, **kwargs) -> str:
        self.seen.append("\n".join(message.text for message in messages))
        return super()._call(messages, *args, **kwargs)


def make_llm(*replies: str) -> RecordingLLM:
    return RecordingLLM(responses=[ROUTE, *replies], seen=[])


@pytest.fixture(scope="module")
def engine(tmp_path_factory: pytest.TempPathFactory) -> Engine:
    path: Path = tmp_path_factory.mktemp("big") / "big.sqlite"
    make_database(path)
    return get_readonly_engine(path)


def names(state) -> list[str]:
    return [table.name for table in state["schema"]]


def test_the_llm_sees_only_the_chosen_tables(engine: Engine) -> None:
    llm = make_llm("SELECT COUNT(*) AS n FROM budgets", ANSWER)
    state = ask("Total planned?", engine, llm, FakeIndex())
    # budgets, plus the tables it links to
    assert names(state) == ["budgets", "departments", "office_buildings"]
    assert "These 3 tables were chosen from 60" in llm.seen[1]
    assert "Table: brands" not in llm.seen[1]


def test_searches_again_when_the_llm_misses_a_table(engine: Engine) -> None:
    llm, index = make_llm(MISSING, COUNT_BRANDS, ANSWER), FakeIndex()
    state = ask("How many are there?", engine, llm, index)
    assert state["result"].rows == [{"n": 40}]
    assert "brands" in names(state)
    # The second search also uses what the LLM said was missing.
    assert index.questions[1] == "How many are there? a table with brands"


def test_searches_again_when_a_query_fails(engine: Engine) -> None:
    llm = make_llm("SELECT brand FROM budgets", COUNT_BRANDS, ANSWER)
    state = ask("How many are there?", engine, llm, FakeIndex())
    assert state["attempts"] == 2
    assert "Table: brands" not in llm.seen[1]
    assert "Table: brands" in llm.seen[2]


def test_searches_again_only_once(engine: Engine) -> None:
    llm, index = make_llm(MISSING, MISSING), FakeIndex()
    with pytest.raises(CannotAnswerError):
        ask("What is the weather?", engine, llm, index)
    assert len(index.questions) == 2


def test_uses_all_tables_if_the_search_is_broken(engine: Engine) -> None:
    llm = make_llm(COUNT_BRANDS, ANSWER)
    state = ask("How many brands?", engine, llm, BrokenIndex())
    assert len(state["schema"]) == 60
    assert "were chosen from" not in llm.seen[1]


def test_a_named_table_is_always_included(engine: Engine) -> None:
    tables = get_schema(engine)
    for question in ("Rows in tax_rates?", "Show the tax rates"):
        chosen = choose_tables(question, tables, FakeIndex())
        assert "tax_rates" in [table.name for table in chosen]


def test_a_small_database_is_not_searched(engine: Engine) -> None:
    tables, index = get_schema(engine)[:20], FakeIndex()
    assert choose_tables("Any question", tables, index) == tables
    assert index.questions == []
