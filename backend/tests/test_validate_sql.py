"""Tests for the SQL safety check."""

import pytest

from app.agent.nodes import InvalidSQLError, UnsafeSQLError, validate_sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM Customer",
        "select Name from Artist limit 5;",
        "SELECT Name FROM Artist UNION SELECT Name FROM Genre",
        "WITH big AS (SELECT * FROM Invoice WHERE Total > 10) SELECT * FROM big",
        "SELECT * FROM Customer WHERE CustomerId IN (SELECT CustomerId FROM Invoice)",
        # Dangerous words are fine when they are only text, names or comments.
        "SELECT * FROM Track WHERE Name = 'Drop Dead; DELETE FROM Track'",
        'SELECT "delete" FROM logs',
        "SELECT 1 /* ; DROP TABLE Customer */",
        # REPLACE() the function is safe, unlike REPLACE INTO.
        "SELECT REPLACE(Name, 'a', 'b') FROM Artist",
    ],
)
def test_allows_select_queries(sql: str) -> None:
    assert validate_sql(sql) == sql


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO Artist (Name) VALUES ('x')",
        "UPDATE Artist SET Name = 'x'",
        "DELETE FROM Artist",
        "DROP TABLE Artist",
        "ALTER TABLE Artist ADD COLUMN age INTEGER",
        "CREATE TABLE copy AS SELECT * FROM Artist",
        "REPLACE INTO Artist VALUES (1, 'x')",
        "PRAGMA writable_schema = 1",
        "ATTACH DATABASE 'other.db' AS other",
        "VACUUM INTO 'copy.db'",
        "dRoP tAbLe Artist",
        "/* harmless */ DROP TABLE Artist",
    ],
)
def test_blocks_other_commands(sql: str) -> None:
    with pytest.raises(UnsafeSQLError, match="Only SELECT"):
        validate_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "WITH x AS (SELECT 1) DELETE FROM Artist",
        "WITH x AS (DELETE FROM Artist RETURNING *) SELECT * FROM x",
        "SELECT * INTO copy FROM Artist",
    ],
)
def test_blocks_changes_hidden_in_a_query(sql: str) -> None:
    with pytest.raises(UnsafeSQLError, match="Only SELECT"):
        validate_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1; DROP TABLE Artist",
        "SELECT 1; SELECT 2",
        "SELECT 1;\n-- comment\nDELETE FROM Artist;",
    ],
)
def test_blocks_multiple_statements(sql: str) -> None:
    with pytest.raises(UnsafeSQLError, match="one SQL statement"):
        validate_sql(sql)


@pytest.mark.parametrize(
    "sql", ["", "   ", ";", "-- only a comment", "SELEC 1", "SELECT 'unclosed"]
)
def test_reports_broken_sql_as_fixable(sql: str) -> None:
    with pytest.raises(InvalidSQLError):
        validate_sql(sql)


def test_syntax_error_says_where_the_problem_is() -> None:
    with pytest.raises(InvalidSQLError, match=r"line 1, column 17: Expected table name$"):
        validate_sql("SELECT FROM WHERE")
