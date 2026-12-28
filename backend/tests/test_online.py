"""Tests for the limits that are used when the app is online."""

import pytest
from pydantic import ValidationError

from app import main, online
from app.config import Settings
from tests.test_accounts import ask, register, tables, upload

CODE = "correct-horse-ü"


def test_a_new_account_needs_the_access_code(new_browser) -> None:
    client = new_browser(access_code=CODE)
    assert client.get("/info").json()["needs_access_code"] is True
    refused = [register(client), register(client, access_code="wrong")]
    assert [reply.status_code for reply in refused] == [403, 403]
    assert CODE not in "".join(reply.text for reply in refused)
    assert register(client, access_code=CODE).status_code == 200


def test_nothing_is_limited_by_default(new_browser) -> None:
    client = new_browser()
    register(client)
    info = client.get("/info").json()
    assert (info["demo"], info["max_upload_mb"]) == (False, 20)
    assert info["needs_access_code"] is False
    assert [ask(client).status_code for _ in range(3)] == [200] * 3


def test_a_short_access_code_is_refused() -> None:
    with pytest.raises(ValidationError, match="at least 12"):
        Settings(_env_file=None, access_code="short")


def test_questions_are_limited_per_day(
    new_browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = new_browser(max_questions_per_day=2)
    register(client)
    assert [ask(client).status_code for _ in range(3)] == [200, 200, 429]
    assert "2 questions per day" in ask(client).json()["detail"]
    monkeypatch.setattr(main.question_limit, "_day", None)  # the next day
    assert ask(client).status_code == 200


def test_a_demo_never_shares_the_owners_tables(new_browser) -> None:
    client = new_browser(demo_mode=True)
    register(client)
    assert tables(client) == {"Artist"}


def test_a_demo_has_a_limited_number_of_accounts(
    new_browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(online, "MAX_DEMO_ACCOUNTS", 1)
    client = new_browser(demo_mode=True)
    assert register(client).status_code == 200
    assert register(client, "ravi@example.com").status_code == 429


def test_demo_uploads_stay_small(new_browser, monkeypatch: pytest.MonkeyPatch) -> None:
    client = new_browser(demo_mode=True)
    register(client)
    big = b"a\n" + b"1\n" * online.DEMO_CSV_BYTES
    reply = client.post("/upload", files={"file": ("big.csv", big)})
    assert (reply.status_code, "up to 2 MB" in reply.text) == (429, True)
    monkeypatch.setattr(online, "DEMO_DATABASE_BYTES", 1000)
    reply = upload(client)
    assert (reply.status_code, "more files" in reply.text) == (429, True)
