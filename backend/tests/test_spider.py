"""Tests for the code that scores the agent on the Spider benchmark."""

import sqlite3
from pathlib import Path

import pytest
from langchain_core.language_models import FakeListChatModel

from app.agent.llm import LLMError
from evals import spider
from evals.spider_data import Question, difficulty

NO_PARTS = {
    "from": {"conds": [], "table_units": [["table_unit", 0]]},
    "select": [False, [[0, None]]],
    "where": [],
    "groupBy": [],
    "having": [],
    "orderBy": [],
    "limit": None,
    "intersect": None,
    "union": None,
    "except": None,
}
QUESTION = Question(7, "How many?", "shop", "SELECT COUNT(*) FROM items", "easy")
TEST = [False, 2, None, 1.0, None]  # column = 1


@pytest.fixture(autouse=True)
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A tiny Spider folder with one database and one question."""
    path = tmp_path / "shop.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        "CREATE TABLE items (name TEXT, price REAL);"
        "INSERT INTO items VALUES ('Pen', 2), ('Bag', 30);"
    )
    connection.close()
    monkeypatch.setattr(spider, "database_path", lambda name: path)
    monkeypatch.setattr(spider, "load_questions", lambda part: [QUESTION])
    monkeypatch.setattr(spider, "RUNS", tmp_path / "runs")


@pytest.mark.parametrize(
    ("found", "correct", "in_order", "expected"),
    [
        ([(1, "a"), (2, "b")], [(2, "b"), (1, "a")], False, True),
        ([(1, "a"), (2, "b")], [(2, "b"), (1, "a")], True, False),
        ([("a", 1)], [(1, "a")], False, True),  # other column order
        ([(0.1 + 0.2,)], [(0.3,)], False, True),
        ([(1,), (1,)], [(1,), (2,)], False, False),
        ([(1,)], [(1,), (1,)], False, False),  # a missing row
        ([(1, 2)], [(1,)], False, False),  # an extra column
        ([], [], False, True),
    ],
)
def test_compares_results(found, correct, in_order: bool, expected: bool) -> None:
    assert spider.same_result(found, correct, in_order) is expected


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, "easy"),
        ({"where": [TEST]}, "easy"),
        ({"where": [TEST, "and", TEST]}, "medium"),
        ({"where": [TEST], "groupBy": [[0]], "orderBy": ["asc", []]}, "hard"),
        ({"except": NO_PARTS}, "hard"),
        ({"except": NO_PARTS, "where": [TEST, "or", TEST]}, "extra hard"),
    ],
)
def test_rates_difficulty(changes: dict, expected: str) -> None:
    assert difficulty({**NO_PARTS, **changes}) == expected


def test_a_run_saves_answers_and_continues() -> None:
    # Only the SQL steps reach the LLM: one failed query and its repair.
    llm = FakeListChatModel(
        responses=["SELECT COUNT(x) FROM items", "SELECT COUNT(*) FROM items"]
    )
    spider.run("final", "test", llm)
    records = spider.read_run(spider.RUNS / "final-test.jsonl")
    assert [(r["number"], r["attempts"], r["correct"]) for r in records] == [
        (7, 2, True)
    ]
    # The question is already answered, so this LLM is never asked.
    spider.run("final", "test", FakeListChatModel(responses=[]))
    assert len(spider.read_run(spider.RUNS / "final-test.jsonl")) == 1


def test_a_wrong_or_missing_answer_counts_as_a_miss() -> None:
    for reply in ("SELECT 5", "CANNOT_ANSWER: no data", "DROP TABLE items"):
        llm = spider.SqlOnlyLLM(inner=FakeListChatModel(responses=[reply]))
        assert spider.answer(QUESTION, llm)["correct"] is False


def test_waits_when_the_limit_is_reached(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "The LLM usage limit was reached. Try again in about 15 minutes."
    problems = [LLMError(text)]

    def answer(question, llm):
        if problems:
            raise problems.pop()
        return {"number": 7, "difficulty": "easy", "attempts": 1, "correct": True}

    waits: list[int] = []
    monkeypatch.setattr(spider, "answer", answer)
    spider.run("final", "test", FakeListChatModel(responses=[]), waits.append)
    assert waits == [900]
