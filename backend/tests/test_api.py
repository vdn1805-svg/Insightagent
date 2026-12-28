"""Tests for the web API, with a temporary database and a fake LLM."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel

from app import db, main
from app.agent.llm import LLMError
from app.main import app, get_chat_model, get_database, get_table_index

CSV = b"City,Amount\nPune,10\nDelhi,30\nMumbai,20\n"
SQL = "SELECT city, amount FROM sales ORDER BY amount DESC"
ROUTE = '{"path": "sql"}'
ANSWER = '{"summary": "Delhi sold the most.", "chart_type": "bar"}'

SetReplies = Callable[..., None]


class FakeIndex:
    """Stands in for the table index, so these tests need no search model."""

    def __init__(self) -> None:
        self.updates = 0
        self.broken = False

    def update(self, tables: list[db.TableInfo]) -> list[str]:
        if self.broken:
            raise OSError("The search model could not be downloaded.")
        self.updates += 1
        return []


@pytest.fixture
def index() -> FakeIndex:
    return FakeIndex()


@pytest.fixture
def client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: FakeIndex
) -> Iterator[TestClient]:
    """An API client whose database has one uploaded table called sales."""
    database = tmp_path / "test.sqlite"
    # Do not touch the real database files.
    monkeypatch.setattr(db, "ensure_database", lambda: database)
    app.dependency_overrides[get_database] = lambda: database
    app.dependency_overrides[get_table_index] = lambda: index
    with TestClient(app) as test_client:
        reply = test_client.post("/upload", files={"file": ("sales.csv", CSV)})
        assert reply.status_code == 200
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def llm_says() -> SetReplies:
    """Choose what the fake LLM will reply, after it has chosen the SQL path."""

    def set_replies(*replies: str) -> None:
        llm = FakeListChatModel(responses=[ROUTE, *replies])
        app.dependency_overrides[get_chat_model] = lambda: llm

    return set_replies


def ask(client: TestClient, question: str = "Sales by city?"):
    return client.post("/ask", json={"question": question})


def test_ask_returns_the_full_answer(client: TestClient, llm_says: SetReplies) -> None:
    llm_says(SQL, ANSWER)
    reply = ask(client)
    assert reply.status_code == 200
    assert reply.json() == {
        "path": "sql",
        "sql": SQL,
        "rows": [
            {"city": "Delhi", "amount": 30},
            {"city": "Mumbai", "amount": 20},
            {"city": "Pune", "amount": 10},
        ],
        "truncated": False,
        "summary": "Delhi sold the most.",
        "chart_type": "bar",
        "attempts": 1,
        "notes": [],
        "forecast": None,
        "tables_used": ["sales"],
        "tables_read": ["sales"],
        "table_count": 1,
    }


def test_ask_fixes_a_failing_query(client: TestClient, llm_says: SetReplies) -> None:
    llm_says("SELECT town FROM sales", SQL, ANSWER)
    reply = ask(client)
    assert reply.status_code == 200
    assert reply.json()["attempts"] == 2


@pytest.mark.parametrize(
    ("replies", "status", "message"),
    [
        (["DROP TABLE sales"], 400, "Only SELECT"),
        (["CANNOT_ANSWER: No weather data."], 422, "No weather data."),
        (["SELECT x FROM sales"] * 3, 422, "after 3 tries"),
    ],
)
def test_ask_explains_failures(
    client: TestClient,
    llm_says: SetReplies,
    replies: list[str],
    status: int,
    message: str,
) -> None:
    llm_says(*replies)
    reply = ask(client)
    assert reply.status_code == status
    assert message in reply.json()["detail"]
    # The table must still be there, whatever happened.
    assert client.get("/eda/sales").json()["row_count"] == 3


@pytest.mark.parametrize(
    ("replies", "reason"),
    [
        (["DELETE FROM sales"], "Only SELECT"),
        # Allowed as text, but stopped inside SQLite on every try.
        (["SELECT * FROM sqlite_master"] * 3, "Table 'sqlite_master' may not be used"),
    ],
)
def test_ask_says_when_a_query_was_blocked(
    client: TestClient, llm_says: SetReplies, replies: list[str], reason: str
) -> None:
    llm_says(*replies)
    reply = ask(client)
    assert reply.status_code == 400
    assert reply.json()["blocked"] is True
    assert "nothing was changed" in reply.json()["detail"]
    assert reason in reply.json()["detail"]


def test_a_normal_failure_is_not_called_blocked(
    client: TestClient, llm_says: SetReplies
) -> None:
    llm_says(*["SELECT x FROM sales"] * 3)
    assert "blocked" not in ask(client).json()


def test_ask_when_the_llm_is_unavailable(client: TestClient) -> None:
    def broken() -> None:
        raise LLMError("GROQ_API_KEY is empty.")

    app.dependency_overrides[get_chat_model] = broken
    reply = ask(client)
    assert reply.status_code == 503
    assert reply.json() == {"detail": "GROQ_API_KEY is empty."}


@pytest.mark.parametrize("question", ["", "   ", "x" * 1001])
def test_ask_rejects_a_bad_question(
    client: TestClient, llm_says: SetReplies, question: str
) -> None:
    llm_says(SQL, ANSWER)
    assert ask(client, question).status_code == 422


def test_ask_can_send_any_sqlite_value(
    client: TestClient, llm_says: SetReplies
) -> None:
    # Infinity and raw bytes cannot be written as JSON.
    llm_says("SELECT 9e999 AS big, x'ff00' AS raw, 1 AS one", ANSWER)
    reply = ask(client)
    assert reply.status_code == 200
    assert reply.json()["rows"] == [{"big": None, "raw": "[binary data]", "one": 1}]


def test_tables_lists_columns(client: TestClient) -> None:
    [table] = client.get("/tables").json()
    assert table["name"] == "sales"
    assert list(table["columns"]) == ["city", "amount"]


def test_eda(client: TestClient) -> None:
    summary = client.get("/eda/sales").json()
    assert summary["row_count"] == 3
    assert summary["columns"][1]["stats"]["max"] == 30.0
    assert client.get("/eda/nope").status_code == 404


def test_upload_rejects_bad_files(client: TestClient) -> None:
    for name in ("notes.txt", "customer.csv"):
        reply = client.post("/upload", files={"file": (name, CSV)})
        assert reply.status_code == 400


def test_only_our_frontend_may_call_the_api(client: TestClient) -> None:
    ours = client.get("/tables", headers={"Origin": "http://localhost:5173"})
    assert ours.headers["access-control-allow-origin"] == "http://localhost:5173"
    other = client.get("/tables", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in other.headers


def test_an_upload_updates_the_index(
    client: TestClient, index: FakeIndex, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert index.updates == 0  # one table needs no search
    monkeypatch.setattr(main, "MANY_TABLES", 1)
    client.post("/upload", files={"file": ("costs.csv", CSV)})
    assert index.updates == 1
    client.post("/upload", files={"file": ("costs.txt", CSV)})  # refused
    assert index.updates == 1


def test_a_broken_index_does_not_break_the_upload(
    client: TestClient, index: FakeIndex, monkeypatch: pytest.MonkeyPatch
) -> None:
    index.broken = True
    monkeypatch.setattr(main, "MANY_TABLES", 1)
    reply = client.post("/upload", files={"file": ("costs.csv", CSV)})
    assert reply.status_code == 200
    assert reply.json()["table"] == "costs"
