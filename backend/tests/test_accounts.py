"""Tests for registering, logging in and the history of each account."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel

from app import accounts, history, main

CSV = b"City,Amount\nPune,10\n"
PASSWORD = "a good password"


def register(client: TestClient, email: str = "asha@example.com", **changes):
    form = {"name": "Asha", "email": email, "password": PASSWORD, **changes}
    return client.post("/auth/register", json=form)


def log_in(client: TestClient, email: str, password: str):
    return client.post("/auth/login", json={"email": email, "password": password})


def tables(client: TestClient) -> set[str]:
    return {table["name"] for table in client.get("/tables").json()}


def ask(client: TestClient, question: str = "How many artists?"):
    return client.post("/ask", json={"question": question})


def upload(client: TestClient, name: str = "mine.csv"):
    return client.post("/upload", files={"file": (name, CSV)})


def test_every_route_with_data_needs_a_login(new_browser) -> None:
    client = new_browser()
    client.cookies.set("insightagent_login", "made-up")
    replies = [
        client.get("/tables"),
        client.get("/eda/Artist"),
        ask(client),
        upload(client),
        client.get("/history"),
        client.get("/history/1"),
        client.delete("/history/1"),
    ]
    assert [reply.status_code for reply in replies] == [401] * 7
    assert client.get("/info").json()["user"] is None


def test_register_logs_in_and_logout_ends_it(new_browser) -> None:
    client = new_browser()
    reply = register(client, " Asha@Example.com ")
    assert reply.json() == {"id": 1, "name": "Asha", "email": "asha@example.com"}
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert client.get("/info").json()["user"]["name"] == "Asha"

    token = client.cookies["insightagent_login"]
    assert client.post("/auth/logout").status_code == 204
    client.cookies.set("insightagent_login", token)
    assert client.get("/tables").status_code == 401  # the old token is useless


def test_login(new_browser) -> None:
    register(new_browser())
    client = new_browser()
    assert log_in(client, "ASHA@example.com", PASSWORD).status_code == 200
    assert client.get("/tables").status_code == 200


def test_wrong_logins_give_no_hints(new_browser) -> None:
    client = new_browser()
    register(client)
    wrong = log_in(client, "asha@example.com", "not it")
    unknown = log_in(client, "nobody@example.com", "not it")
    assert (wrong.status_code, unknown.status_code) == (401, 401)
    assert wrong.json() == unknown.json()


def test_many_wrong_passwords_are_stopped(
    new_browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(accounts, "MAX_FAILED_LOGINS", 2)
    client = new_browser()
    register(client)
    for _ in range(2):
        log_in(client, "asha@example.com", "not it")
    assert "Too many" in log_in(client, "asha@example.com", PASSWORD).json()["detail"]
    monkeypatch.setattr(accounts, "FAILED_LOGIN_SECONDS", 0)  # later
    assert log_in(client, "asha@example.com", PASSWORD).status_code == 200


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"email": "no-at-sign"}, 400),
        ({"password": "short"}, 422),
        ({"name": " "}, 422),
    ],
)
def test_bad_forms_are_refused(new_browser, changes: dict, status: int) -> None:
    assert register(new_browser(), **changes).status_code == status


def test_an_email_can_have_only_one_account(new_browser) -> None:
    client = new_browser()
    register(client)
    reply = register(client, "ASHA@example.com")
    assert (reply.status_code, "already" in reply.json()["detail"]) == (400, True)


def test_passwords_and_tokens_are_not_stored(new_browser, tmp_path: Path) -> None:
    client = new_browser()
    register(client)
    stored = (tmp_path / "accounts" / "accounts.sqlite").read_bytes()
    assert PASSWORD.encode() not in stored
    assert client.cookies["insightagent_login"].encode() not in stored


def test_an_expired_login_stops_working(
    new_browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(accounts, "SESSION_SECONDS", -1)
    client = new_browser()
    register(client)
    assert client.get("/tables").status_code == 401


def test_people_do_not_see_each_others_data(new_browser) -> None:
    first, second = new_browser(), new_browser()
    register(first)
    register(second, "ravi@example.com")
    assert tables(first) == {"Artist", "earlier"}  # the first account keeps old uploads
    assert tables(second) == {"Artist"}
    upload(first)
    ask(first)
    assert "mine" in tables(first)
    assert tables(second) == {"Artist"}

    items = first.get("/history").json()
    assert [item["kind"] for item in items] == ["question", "upload"]
    assert second.get("/history").json() == []
    for item in items:
        assert second.get(f"/history/{item['id']}").status_code == 404
        assert second.delete(f"/history/{item['id']}").status_code == 404
    assert len(first.get("/history").json()) == 2


def test_history_keeps_the_full_answer(new_browser) -> None:
    client = new_browser()
    register(client)
    answer = ask(client).json()
    item = client.get(f"/history/{answer['history_id']}").json()
    assert item["title"] == "How many artists?"
    assert item["detail"] == {**answer, "history_id": None}


def test_history_keeps_questions_without_an_answer(new_browser) -> None:
    client = new_browser()
    register(client)
    ask(client)
    llm = FakeListChatModel(responses=['{"path": "sql"}', "DROP TABLE Artist"])
    client.app.dependency_overrides[main.get_chat_model] = lambda: llm
    refused = ask(client, "Delete everything").json()
    [item, _] = client.get("/history").json()
    detail = client.get(f"/history/{item['id']}").json()["detail"]
    assert detail == {"error": refused["detail"], "blocked": True}


def test_history_can_be_deleted_and_stays_small(
    new_browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(history, "MAX_ITEMS", 2)
    client = new_browser()
    register(client)
    upload(client)
    for number in range(3):
        ask(client, f"Question {number}")
    items = client.get("/history").json()
    assert [item["title"] for item in items] == ["Question 2", "Question 1", "mine.csv"]
    assert client.delete(f"/history/{items[0]['id']}").status_code == 204
    assert len(client.get("/history").json()) == 2


def test_long_answers_are_saved_in_part() -> None:
    rows = [{"n": number} for number in range(500)]
    saved = history.json.loads(history._to_json({"rows": rows, "truncated": False}))
    assert (len(saved["rows"]), saved["truncated"]) == (100, True)
    saved = history.json.loads(history._to_json({"rows": [{"x": "a" * 2_000_000}]}))
    assert saved["rows"] == []


def test_tables_are_described(new_browser) -> None:
    client = new_browser()
    register(client)
    upload(client)
    listed = {table["name"]: table for table in client.get("/tables").json()}
    assert listed["mine"] == {
        "name": "mine",
        "description": "A file you uploaded. Each row has city and amount.",
        "row_count": 1,
        "uploaded": True,
    }
    assert listed["Artist"]["uploaded"] is False
