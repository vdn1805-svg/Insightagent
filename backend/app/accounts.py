"""Accounts: register, log in, and stay logged in.

Every account has its own database file, so people never see each other's data.
Passwords and login tokens are only stored as hashes. Someone who reads the file
cannot log in with it.
"""

import hashlib
import re
import secrets
import shutil
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from pydantic import BaseModel

SESSION_SECONDS = 30 * 24 * 60 * 60
MAX_FAILED_LOGINS = 10  # for one email address
FAILED_LOGIN_SECONDS = 15 * 60
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

TABLES = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS history_of_user ON history (user_id, kind, id);
"""


class AccountError(Exception):
    """The account cannot be created. The message explains why."""


class LoginError(Exception):
    """The person is not logged in, or the login failed."""


class User(BaseModel):
    """The person who is logged in."""

    id: int
    name: str
    email: str


def hash_password(password: str) -> str:
    """Hash a password with scrypt, which is slow on purpose to stop guessing."""
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def is_password(password: str, stored: str) -> bool:
    """Check a password against its stored hash."""
    salt, expected = (bytes.fromhex(part) for part in stored.split("$"))
    return secrets.compare_digest(_scrypt(password, salt), expected)


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5)


# Checked when the email is unknown, so that both cases take equally long.
_NO_ACCOUNT = hash_password(secrets.token_hex())


class Accounts:
    """Stores the accounts in one folder, next to the database of each account."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._failed: dict[str, list[float]] = {}
        self._lock = Lock()

    @contextmanager
    def open(self) -> Iterator[sqlite3.Connection]:
        """Open the accounts file. Changes are saved if no error happens."""
        self._folder.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self._folder / "accounts.sqlite", timeout=10)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript(TABLES)
            with connection:
                yield connection
        finally:
            connection.close()

    def database(self, user: User) -> Path:
        """Return the database that belongs to this person only."""
        return self._folder / f"user_{user.id}.sqlite"

    def register(
        self, name: str, email: str, password: str, choose_data: Callable[[int], Path]
    ) -> User:
        """Create an account with its own copy of the data.

        choose_data: gets the number of existing accounts and returns the database
        to copy. It can also raise an error to refuse the account.
        """
        email = email.strip().lower()
        if not EMAIL.fullmatch(email):
            raise AccountError("Please enter a valid email address.")
        password_hash = hash_password(password)
        with self.open() as connection:
            # Only one person at a time, so there can be only one first account.
            connection.execute("BEGIN IMMEDIATE")
            count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            original = choose_data(count)
            try:
                cursor = connection.execute(
                    "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                    (name, email, password_hash),
                )
            except sqlite3.IntegrityError as error:
                raise AccountError("This email already has an account.") from error
            user = User(id=cursor.lastrowid, name=name, email=email)
            shutil.copyfile(original, self.database(user))
        return user

    def check_login(self, email: str, password: str) -> User:
        """Return the person, or refuse a wrong email or password."""
        email = email.strip().lower()
        self._refuse_after_many_failures(email)
        with self.open() as connection:
            row = connection.execute(
                "SELECT id, name, password_hash FROM users WHERE email = ?", (email,)
            ).fetchone()
        correct = is_password(password, row[2] if row else _NO_ACCOUNT)
        if row is None or not correct:
            with self._lock:
                self._failed.setdefault(email, []).append(time.monotonic())
            # The same message for both, so nobody can find out who has an account.
            raise LoginError("The email or the password is not correct.")
        with self._lock:
            self._failed.pop(email, None)
        return User(id=row[0], name=row[1], email=email)

    def _refuse_after_many_failures(self, email: str) -> None:
        """Stop programs that try many passwords."""
        start = time.monotonic() - FAILED_LOGIN_SECONDS
        with self._lock:
            recent = {
                key: [moment for moment in moments if moment > start]
                for key, moments in self._failed.items()
            }
            self._failed = {key: moments for key, moments in recent.items() if moments}
            if len(self._failed.get(email, [])) >= MAX_FAILED_LOGINS:
                raise LoginError("Too many wrong passwords. Try again in 15 minutes.")

    def start_session(self, user: User) -> str:
        """Log a person in. Return the token that their browser will keep."""
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self.open() as connection:
            connection.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
            connection.execute(
                "INSERT INTO sessions VALUES (?, ?, ?)",
                (_hash_token(token), user.id, now + SESSION_SECONDS),
            )
        return token

    def find_user(self, token: str | None) -> User | None:
        """Return who the token belongs to, or None if it is not valid."""
        if not token:
            return None
        with self.open() as connection:
            row = connection.execute(
                "SELECT users.id, name, email FROM sessions "
                "JOIN users ON users.id = user_id "
                "WHERE token_hash = ? AND expires_at > ?",
                (_hash_token(token), time.time()),
            ).fetchone()
        return User(id=row[0], name=row[1], email=row[2]) if row else None

    def end_session(self, token: str) -> None:
        """Log a person out. The token stops working at once."""
        with self.open() as connection:
            connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),)
            )


def _hash_token(token: str) -> str:
    # Tokens are long and random, so a fast hash is enough for them.
    return hashlib.sha256(token.encode()).hexdigest()
