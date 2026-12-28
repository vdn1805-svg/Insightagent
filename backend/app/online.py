"""Limits for when the app is on the internet. All of them are off by default.

- An access code, without which nobody can create an account
- A limit on questions per day, because every question uses the LLM plan
- A demo mode, which keeps the uploads and the number of accounts small
"""

import secrets
import time
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Lock

WRONG_CODE_SECONDS = 1.0  # makes guessing slow
MAX_DEMO_ACCOUNTS = 50
DEMO_CSV_BYTES = 2 * 1024 * 1024
DEMO_DATABASE_BYTES = 8 * 1024 * 1024


class AccessCodeError(Exception):
    """The access code is missing or wrong."""


class LimitError(Exception):
    """A limit of the online version was reached."""


def check_access_code(given: str, expected: str) -> None:
    """Refuse a wrong code. An empty expected code allows everyone."""
    # compare_digest takes equally long for every guess, so timing gives no hints.
    if expected and not secrets.compare_digest(given.encode(), expected.encode()):
        time.sleep(WRONG_CODE_SECONDS)
        raise AccessCodeError("The access code is not correct.")


def check_demo_accounts(count: int) -> None:
    """Refuse a new account if the demo has too many."""
    if count >= MAX_DEMO_ACCOUNTS:
        raise LimitError("The demo has no room for more accounts right now.")


class QuestionLimit:
    """Counts the questions of all visitors together. It starts again each day."""

    def __init__(self) -> None:
        self._day: date | None = None
        self._count = 0
        self._lock = Lock()

    def use_one(self, limit: int) -> None:
        """Count one question, or refuse it. A limit of 0 means no limit."""
        today = datetime.now(UTC).date()
        with self._lock:
            if today != self._day:
                self._day, self._count = today, 0
            if limit and self._count >= limit:
                raise LimitError(
                    f"The limit of {limit} questions per day was reached. "
                    "Please come back tomorrow."
                )
            self._count += 1


def check_upload(database: Path, content: bytes) -> None:
    """Keep the uploads of a demo account small."""
    if len(content) > DEMO_CSV_BYTES:
        size = DEMO_CSV_BYTES >> 20
        raise LimitError(f"In the demo, files can have up to {size} MB.")
    if database.stat().st_size + len(content) > DEMO_DATABASE_BYTES:
        raise LimitError("In the demo, you cannot upload more files.")
