"""History: the questions, answers and uploads of each account."""

import json
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel

from app.accounts import Accounts, User

MAX_ITEMS = 100  # of each kind for one account. Older ones are deleted.
MAX_SAVED_ROWS = 100  # of each answer
MAX_SAVED_LENGTH = 1_000_000

Kind = Literal["question", "upload"]


class HistoryItem(BaseModel):
    """One line in the history."""

    id: int
    kind: Kind
    title: str  # the question or the file name
    created_at: datetime


class HistoryDetail(HistoryItem):
    """One line with everything that was saved."""

    detail: dict[str, Any]


class History:
    """Saves and finds the history. Every method needs the person it belongs to."""

    def __init__(self, accounts: Accounts) -> None:
        self._accounts = accounts

    def add(self, user: User, kind: Kind, title: str, detail: dict[str, Any]) -> int:
        """Save one line and return its id."""
        now = datetime.now(UTC).isoformat(timespec="seconds")
        with self._accounts.open() as connection:
            cursor = connection.execute(
                "INSERT INTO history (user_id, kind, title, detail, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (user.id, kind, title, _to_json(detail), now),
            )
            connection.execute(
                "DELETE FROM history WHERE user_id = ? AND kind = ? AND id NOT IN ("
                "SELECT id FROM history WHERE user_id = ? AND kind = ? "
                "ORDER BY id DESC LIMIT ?)",
                (user.id, kind, user.id, kind, MAX_ITEMS),
            )
        return cursor.lastrowid

    def list(self, user: User) -> list[HistoryItem]:
        """Return all lines, the newest first."""
        with self._accounts.open() as connection:
            rows = connection.execute(
                "SELECT id, kind, title, created_at FROM history "
                "WHERE user_id = ? ORDER BY id DESC",
                (user.id,),
            ).fetchall()
        return [
            HistoryItem(id=row[0], kind=row[1], title=row[2], created_at=row[3])
            for row in rows
        ]

    def get(self, user: User, item_id: int) -> HistoryDetail | None:
        """Return one line, or None if this person has no such line."""
        with self._accounts.open() as connection:
            row = connection.execute(
                "SELECT id, kind, title, created_at, detail FROM history "
                "WHERE user_id = ? AND id = ?",
                (user.id, item_id),
            ).fetchone()
        if row is None:
            return None
        return HistoryDetail(
            id=row[0],
            kind=row[1],
            title=row[2],
            created_at=row[3],
            detail=json.loads(row[4]),
        )

    def delete(self, user: User, item_id: int) -> bool:
        """Delete one line. Return False if this person has no such line."""
        with self._accounts.open() as connection:
            cursor = connection.execute(
                "DELETE FROM history WHERE user_id = ? AND id = ?", (user.id, item_id)
            )
        return cursor.rowcount > 0


def _to_json(detail: dict[str, Any]) -> str:
    """Save long results only in part, so that the file stays small."""
    rows = detail.get("rows", [])
    if len(rows) > MAX_SAVED_ROWS:
        detail = {**detail, "rows": rows[:MAX_SAVED_ROWS], "truncated": True}
    text = json.dumps(detail)
    if len(text) > MAX_SAVED_LENGTH:
        text = json.dumps({**detail, "rows": [], "truncated": True})
    return text
