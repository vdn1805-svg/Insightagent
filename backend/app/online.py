"""Protection for when the app is on the internet. All of it is off by default.

- A password for the whole app
- A limit on questions per day, because every question uses the LLM plan
- A demo mode, in which every visitor works on a private copy of the sample data
"""

import re
import secrets
import shutil
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Lock

FAILED_LOGIN_SECONDS = 1.0  # makes guessing passwords slow
MAX_VISITORS = 20  # the oldest copy is deleted when more people come
DEMO_CSV_BYTES = 2 * 1024 * 1024
DEMO_DATABASE_BYTES = 8 * 1024 * 1024
VISITOR_ID = re.compile(r"[0-9a-f]{32}")


class WrongPasswordError(Exception):
    """The password is missing or wrong."""


class LimitError(Exception):
    """A limit of the online version was reached."""


def check_password(given: str, expected: str) -> None:
    """Refuse a wrong password. An empty expected password allows everyone."""
    # compare_digest takes equally long for every guess, so timing gives no hints.
    if expected and not secrets.compare_digest(given.encode(), expected.encode()):
        if given:
            time.sleep(FAILED_LOGIN_SECONDS)
        raise WrongPasswordError("Please enter the password.")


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


class Visitors:
    """Gives every visitor a private copy of the sample database."""

    def __init__(self, folder: Path, on_delete: Callable[[Path], None]) -> None:
        self._folder = folder
        self._on_delete = on_delete  # closes the connections to a deleted copy
        self._last_seen: dict[str, float] = {}
        self._lock = Lock()

    def database(self, visitor: str | None, original: Path) -> tuple[str, Path]:
        """Return the visitor's id and database. Unknown visitors get new ones."""
        with self._lock:
            # Only ids that were made here count, so a made-up id opens no file.
            if visitor is None or visitor not in self._last_seen:
                visitor = secrets.token_hex(16)
                self._make_room()
                self._folder.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(original, self._path(visitor))
            self._last_seen[visitor] = time.monotonic()
            return visitor, self._path(visitor)

    def _path(self, visitor: str) -> Path:
        assert VISITOR_ID.fullmatch(visitor)
        return self._folder / f"{visitor}.sqlite"

    def _make_room(self) -> None:
        """Delete the copies that were not used for the longest time."""
        while len(self._last_seen) >= MAX_VISITORS:
            oldest = min(self._last_seen, key=self._last_seen.__getitem__)
            del self._last_seen[oldest]
            self._on_delete(self._path(oldest))
            self._path(oldest).unlink(missing_ok=True)


def check_upload(database: Path, content: bytes) -> None:
    """Keep the uploads of a demo visitor small."""
    if len(content) > DEMO_CSV_BYTES:
        size = DEMO_CSV_BYTES >> 20
        raise LimitError(f"In the demo, files can have up to {size} MB.")
    if database.stat().st_size + len(content) > DEMO_DATABASE_BYTES:
        raise LimitError("In the demo, you cannot upload more files.")
