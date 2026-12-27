"""Tests that personal data never reaches the LLM."""

import sqlite3
from pathlib import Path

import pytest
from langchain_core.language_models import FakeListChatModel
from sqlalchemy import Engine

from app.agent.graph import ask
from app.agent.nodes import fix_sql
from app.agent.privacy import Masker
from app.db import get_readonly_engine

ROUTE = '{"path": "sql"}'
SECRETS = ["asha@example.com", "98765", "12 Hill Road", "1990-04-17", "hunter2"]


@pytest.mark.parametrize(
    ("value", "column", "expected"),
    [
        ("asha@example.com", "contact", "[email 1]"),
        ("Write to asha.k@mail.example.co.in today", "note", "Write to [email 1] today"),
        ("+1 (403) 262-3443", "x", "[phone 1]"),
        ("9876543210", "x", "[phone 1]"),
        (9876543210, "mobile_no", "[phone 1]"),
        ("4111 1111 1111 1111", "x", "[card 1]"),
        ("1234 5678 9012", "x", "[id number 1]"),
        ("ABCDE1234F", "x", "[id number 1]"),
        ("12 Hill Road", "BillingAddress", "[address 1]"),
        (411001, "pincode", "[address 1]"),
        ("1990-04-17", "BirthDate", "[birth date 1]"),
        ("hunter2", "user_password", "[secret 1]"),
    ],
)
def test_hides_personal_values(value: object, column: str, expected: str) -> None:
    assert Masker().hide(value, [column]) == expected


@pytest.mark.parametrize(
    ("value", "column"),
    [
        ("Pune", "city"),
        ("2024-05-31 10:00:00", "order_date"),
        ("2024-05-31T10:00:00+05:30", "order_date"),
        ("AC/DC", "Name"),
        (17424, "order_id"),
        (9876543210, "revenue"),  # a large amount, not a phone number
        (12, "email_count"),
        (351737.01, "total_sales"),
        ("Pancake", "product"),  # "pan" is only personal as a whole word
        ("ORD-2024-000123", "order_no"),
        (None, "email"),
        ("", "email"),
    ],
)
def test_keeps_normal_values(value: object, column: str) -> None:
    assert Masker().hide(value, [column]) == value


def test_restores_only_what_it_has_hidden() -> None:
    masker = Masker()
    first = masker.hide("a@x.com", ["email"])
    second = masker.hide("b@x.com", ["email"])
    assert masker.hide("a@x.com", ["email"]) == first != second
    assert masker.restore(f"{second}, {first}, [email 9]") == "b@x.com, a@x.com, [email 9]"


class RecordingLLM(FakeListChatModel):
    """A fake LLM that remembers everything it was sent."""

    seen: list[str] = []

    def _call(self, messages, *args, **kwargs) -> str:
        self.seen.append("\n".join(message.text for message in messages))
        return super()._call(messages, *args, **kwargs)


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    path = tmp_path / "test.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE people (name TEXT, email TEXT, mobile INTEGER, home_address TEXT,
                             dob TEXT, password TEXT, spent REAL);
        INSERT INTO people VALUES ('Asha', 'asha@example.com', 9876543210,
                                   '12 Hill Road', '1990-04-17', 'hunter2', 500);
        """
    )
    connection.close()
    return get_readonly_engine(path)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM people",
        # Renamed columns, so the new names give no hint.
        "SELECT home_address AS a, dob AS b, password AS c, mobile AS d FROM people",
        "SELECT name || ' lives at ' || home_address AS text FROM people",
    ],
)
def test_no_prompt_contains_personal_data(engine: Engine, sql: str) -> None:
    answer = '{"summary": "Done.", "chart_type": "table"}'
    llm = RecordingLLM(responses=[ROUTE, "SELECT nope FROM people", sql, answer], seen=[])
    state = ask("Who are our customers?", engine, llm)
    assert len(llm.seen) == 4  # path, query, fixed query, summary
    for secret in SECRETS:
        assert secret not in "\n".join(llm.seen)
    assert "12 Hill Road" in str(state["result"].rows)  # the user still sees it


def test_the_user_sees_the_real_value_in_the_summary(engine: Engine) -> None:
    replies = [
        ROUTE,
        "SELECT name, email FROM people",
        '{"summary": "Asha\'s email is [email 1].", "chart_type": "table"}',
    ]
    state = ask("What is Asha's email?", engine, FakeListChatModel(responses=replies))
    assert state["summary"] == "Asha's email is asha@example.com."
    assert state["result"].rows[0]["email"] == "asha@example.com"


def test_an_error_message_does_not_leak() -> None:
    llm = RecordingLLM(responses=["SELECT 1"], seen=[])
    fix_sql("?", [], "SELECT x", "'asha@example.com' is not a date.", llm)
    assert "asha@example.com" not in llm.seen[0]
    assert "'[email 1]' is not a date." in llm.seen[0]
