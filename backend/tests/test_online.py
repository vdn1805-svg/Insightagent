"""Tests for the protection that is used when the app is online."""

import shutil
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel
from pydantic import ValidationError

from app import db, main, online
from app.config import Settings, get_settings

PASSWORD = "correct-horse-ü"
CSV = b"City,Amount\nPune,10\n"
REPLIES = [
    '{"path": "sql"}',
    "SELECT COUNT(*) AS n FROM Artist",
    '{"summary": "One artist.", "chart_type": "table"}',
]
Start = Callable[..., TestClient]


@pytest.fixture
def start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Start]:
    """Start the app with chosen settings. Each call is a new browser."""
    original, working = tmp_path / "original.sqlite", tmp_path / "working.sqlite"
    connection = sqlite3.connect(original)
    connection.executescript(
        "CREATE TABLE Artist (Name TEXT); INSERT INTO Artist VALUES ('AC/DC');"
    )
    connection.close()
    shutil.copyfile(original, working)
    connection = sqlite3.connect(working)
    connection.execute("CREATE TABLE owner_secrets (x TEXT)")
    connection.close()

    monkeypatch.setattr(db, "CHINOOK_PATH", original)
    monkeypatch.setattr(db, "DATABASE_PATH", working)
    monkeypatch.setattr(online, "FAILED_LOGIN_SECONDS", 0)
    visitors = online.Visitors(tmp_path / "visitors", main._close_database)
    monkeypatch.setattr(main, "visitors", visitors)
    monkeypatch.setattr(main, "question_limit", online.QuestionLimit())
    llm = FakeListChatModel(responses=REPLIES)
    main.app.dependency_overrides[main.get_chat_model] = lambda: llm

    def start_app(**values) -> TestClient:
        settings = Settings(_env_file=None, **values)
        main.app.dependency_overrides[get_settings] = lambda: settings
        return TestClient(main.app)

    yield start_app
    main.app.dependency_overrides.clear()
    main._open_readonly.cache_clear()


def tables(client: TestClient) -> set[str]:
    return {table["name"] for table in client.get("/tables").json()}


def ask(client: TestClient):
    return client.post("/ask", json={"question": "How many artists?"})


@pytest.mark.parametrize("header", [{}, {"X-App-Password": "wrong"}])
def test_every_route_needs_the_password(start: Start, header: dict) -> None:
    client = start(app_password=PASSWORD)
    replies = [
        client.get("/info", headers=header),
        client.get("/tables", headers=header),
        client.get("/eda/Artist", headers=header),
        client.post("/ask", json={"question": "Hi"}, headers=header),
        client.post("/upload", files={"file": ("a.csv", CSV)}, headers=header),
    ]
    assert [reply.status_code for reply in replies] == [401] * 5
    assert PASSWORD not in "".join(reply.text for reply in replies)


def test_the_right_password_opens_the_app(start: Start) -> None:
    client = start(app_password=PASSWORD)
    # The page sends special characters in the form they have in a URL.
    reply = client.get("/tables", headers={"X-App-Password": "correct-horse-%C3%BC"})
    assert reply.status_code == 200


def test_nothing_is_limited_by_default(start: Start) -> None:
    client = start()
    assert client.get("/info").json() == {"demo": False, "max_upload_mb": 20}
    assert [ask(client).status_code for _ in range(3)] == [200] * 3
    assert "visitor" not in client.cookies


def test_a_short_password_is_refused() -> None:
    with pytest.raises(ValidationError, match="at least 12"):
        Settings(_env_file=None, app_password="short")


def test_questions_are_limited_per_day(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = start(max_questions_per_day=2)
    assert [ask(client).status_code for _ in range(3)] == [200, 200, 429]
    assert "2 questions per day" in ask(client).json()["detail"]
    monkeypatch.setattr(main.question_limit, "_day", None)  # the next day
    assert ask(client).status_code == 200


def test_demo_visitors_do_not_see_each_other(start: Start) -> None:
    first = start(demo_mode=True)
    second = TestClient(main.app)
    assert tables(first) == tables(second) == {"Artist"}  # not the owner's table
    assert first.post("/upload", files={"file": ("mine.csv", CSV)}).status_code == 200
    assert tables(first) == {"Artist", "mine"}
    assert tables(second) == {"Artist"}


@pytest.mark.parametrize("cookie", ["../working", "a" * 32, ""])
def test_a_made_up_visitor_id_opens_nothing(start: Start, cookie: str) -> None:
    client = start(demo_mode=True)
    reply = client.get("/tables", headers={"Cookie": f"visitor={cookie}"})
    assert [table["name"] for table in reply.json()] == ["Artist"]
    assert client.cookies["visitor"] != cookie


def test_old_demo_copies_are_deleted(
    start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(online, "MAX_VISITORS", 2)
    first = start(demo_mode=True)
    first.post("/upload", files={"file": ("mine.csv", CSV)})
    others = [TestClient(main.app) for _ in range(2)]
    for other in others:
        tables(other)
    assert len(list((tmp_path / "visitors").glob("*.sqlite"))) == 2
    assert tables(first) == {"Artist"}  # a fresh copy


def test_demo_uploads_stay_small(start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    client = start(demo_mode=True)
    big = b"a\n" + b"1\n" * online.DEMO_CSV_BYTES
    reply = client.post("/upload", files={"file": ("big.csv", big)})
    assert (reply.status_code, "up to 2 MB" in reply.text) == (429, True)
    monkeypatch.setattr(online, "DEMO_DATABASE_BYTES", 1000)
    reply = client.post("/upload", files={"file": ("small.csv", CSV)})
    assert (reply.status_code, "more files" in reply.text) == (429, True)
