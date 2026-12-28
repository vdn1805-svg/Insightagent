"""Things that several test files share."""

import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel

from app import db, main
from app.accounts import Accounts
from app.config import Settings, get_settings
from app.history import History

LLM_REPLIES = [
    '{"path": "sql"}',
    "SELECT COUNT(*) AS n FROM Artist",
    '{"summary": "One artist.", "chart_type": "table"}',
]
Browser = Callable[..., TestClient]


@pytest.fixture
def new_browser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Browser]:
    """Open the app like a new visitor. Settings can be given, such as demo_mode."""
    original, working = tmp_path / "original.sqlite", tmp_path / "working.sqlite"
    for path, extra in ((original, ""), (working, "CREATE TABLE earlier (x TEXT);")):
        connection = sqlite3.connect(path)
        connection.executescript(
            "CREATE TABLE Artist (Name TEXT); INSERT INTO Artist VALUES ('AC/DC');"
            + extra
        )
        connection.close()
    accounts = Accounts(tmp_path / "accounts")
    monkeypatch.setattr(db, "CHINOOK_PATH", original)
    monkeypatch.setattr(db, "DATABASE_PATH", working)
    monkeypatch.setattr(main, "accounts", accounts)
    monkeypatch.setattr(main, "history", History(accounts))
    monkeypatch.setattr(main.online, "WRONG_CODE_SECONDS", 0)
    monkeypatch.setattr(main, "question_limit", main.online.QuestionLimit())
    llm = FakeListChatModel(responses=LLM_REPLIES)
    main.app.dependency_overrides[main.get_chat_model] = lambda: llm

    def open_browser(**settings) -> TestClient:
        values = Settings(_env_file=None, **settings)
        main.app.dependency_overrides[get_settings] = lambda: values
        return TestClient(main.app)

    yield open_browser
    main.app.dependency_overrides.clear()
    for name in accounts._folder.glob("user_*.sqlite"):
        main._open_readonly(name).dispose()
    main._open_readonly.cache_clear()
