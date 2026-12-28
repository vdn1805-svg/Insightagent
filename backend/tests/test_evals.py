"""Tests for the code that measures the table search."""

from app.db import TableInfo
from evals.questions import FINAL, PRACTICE
from evals.table_search import keyword_search, score
from samples.make_big_company import parse_tables

TABLES = [
    TableInfo("stores", {"city": "TEXT"}, [], []),
    TableInfo("songs", {"album": "TEXT"}, [], []),
]


def test_the_questions_use_real_tables_and_do_not_repeat() -> None:
    needed = set().union(*PRACTICE.values(), *FINAL.values())
    assert needed <= set(parse_tables())
    assert not set(PRACTICE) & set(FINAL)
    assert len(PRACTICE) + len(FINAL) == 30


def test_keyword_search_matches_words() -> None:
    search = keyword_search(TABLES)
    assert search("Which album is new?")[0] == "songs"
    assert search("What does each store sell?")[0] == "stores"


def test_a_question_is_solved_only_if_all_tables_are_found() -> None:
    questions = {"one": {"stores"}, "both": {"stores", "songs"}}
    result = score(lambda question: ["stores"], questions, TABLES)
    assert result.solved == 1
    assert result.tables == 1
    assert result.tokens > 0
