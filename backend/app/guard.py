"""Watches each query while SQLite runs it, and stops it if it breaks a rule.

The SQL parser in the agent checks the text of a query. This guard works inside
SQLite, so it also sees what the text hides.
"""

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager

MAX_SECONDS = 10.0
MAX_VALUE_BYTES = 1_000_000  # one value, or one whole row
MAX_LIKE_PATTERN = 100  # long LIKE patterns with many % can be extremely slow
STEPS_BETWEEN_CHECKS = 10_000  # a few thousand checks per second cost almost nothing

# Everything that is not listed here is refused. Left out on purpose: regexp (a bad
# pattern can freeze Python), randomblob and zeroblob (they fill the memory),
# load_extension (it runs other programs) and functions about SQLite itself.
SAFE_FUNCTIONS = frozenset(
    """
    count sum total avg min max group_concat string_agg
    row_number rank dense_rank percent_rank cume_dist ntile lag lead
    first_value last_value nth_value
    date time datetime julianday unixepoch strftime timediff
    current_date current_time current_timestamp
    abs round ceil ceiling floor trunc sign mod pow power sqrt exp
    ln log log2 log10 pi sin cos tan asin acos atan atan2 degrees radians
    length lower upper trim ltrim rtrim substr substring replace instr
    like glob char unicode hex quote printf format concat concat_ws
    coalesce ifnull nullif iif typeof
    json json_extract json_array_length json_type json_valid -> ->>
    """.split()
)

INTERNAL = ("sqlite_", "pragma_")  # how the names of SQLite's own tables start


def set_size_limits(connection: sqlite3.Connection) -> None:
    """Limit how large a single value or LIKE pattern may be."""
    connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
    connection.setlimit(sqlite3.SQLITE_LIMIT_LIKE_PATTERN_LENGTH, MAX_LIKE_PATTERN)


class QueryGuard:
    """Guards one query. If it was stopped, reason says why."""

    def __init__(self) -> None:
        self.reason: str | None = None
        self.timed_out = False
        self._tables: set[str] = set()
        self._deadline = 0.0

    @contextmanager
    def watch(self, connection: sqlite3.Connection) -> Iterator[None]:
        """Apply the rules to every query that runs inside this block."""
        self._tables = _user_tables(connection)
        self._deadline = time.monotonic() + MAX_SECONDS
        connection.set_authorizer(self._allow)
        connection.set_progress_handler(self._out_of_time, STEPS_BETWEEN_CHECKS)
        try:
            yield
        finally:
            # The connection goes back to the pool, so remove the rules again.
            connection.set_progress_handler(None, 0)
            connection.set_authorizer(None)

    def _allow(self, action: int, first: str | None, second: str | None, *_) -> int:
        """SQLite asks this before it does anything. Say yes only to safe steps."""
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            if self._may_read(first or "", column=second or ""):
                return sqlite3.SQLITE_OK
            self.reason = (
                f"Table '{first}' may not be used. Use only tables in the schema."
            )
        elif action == sqlite3.SQLITE_FUNCTION:
            if second and second.lower() in SAFE_FUNCTIONS:
                return sqlite3.SQLITE_OK
            self.reason = f"Function '{second}' may not be used."
        else:
            self.reason = "Only reading data is allowed."
        return sqlite3.SQLITE_DENY

    def _may_read(self, table: str, column: str) -> bool:
        """Allow the user's tables, and names that the query defines itself."""
        if column:
            return table in self._tables
        # Without a column, as in COUNT(*), SQLite passes the name as it is written
        # in the query. That can also be a name from "WITH n AS (...)".
        return not table.lower().startswith(INTERNAL)

    def _out_of_time(self) -> bool:
        """SQLite calls this regularly and stops the query when it returns True."""
        if time.monotonic() <= self._deadline:
            return False
        self.timed_out = True
        self.reason = (
            f"The query was stopped because it took over {MAX_SECONDS:g} seconds. "
            "Use a simpler query, and check that every JOIN has a condition."
        )
        return True


def _user_tables(connection: sqlite3.Connection) -> set[str]:
    """Return the real tables, without the internal ones of SQLite."""
    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {name for (name,) in rows if not name.lower().startswith(INTERNAL)}
