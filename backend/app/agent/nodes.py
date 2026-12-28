"""The steps (nodes) of the text-to-SQL agent."""

import re
from typing import Any, Literal, get_args

import sqlglot
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError, field_validator
from sqlglot import exp
from sqlglot.errors import ParseError, SqlglotError

from app.agent.llm import LLMError, ask_llm
from app.agent.privacy import Masker
from app.agent.prompts import (
    CANNOT_ANSWER,
    CHOOSE_PATH,
    FETCH_RULES,
    FIX_SQL,
    GENERATE_SQL,
    WRITE_ANSWER,
    format_result,
    format_schema,
)
from app.db import QueryResult, TableInfo
from app.ml.timeseries import Frequency

ChartType = Literal["bar", "line", "pie", "table"]
AnalysisPath = Literal["sql", "forecast", "anomaly"]

# Matches 2024, 2024-05, 2024-05-31 and 2024-05-31 00:00:00
DATE = re.compile(r"(19|20)\d\d(-\d\d(-\d\d([ T].*)?)?)?")

# Commands that change data. They are blocked even when hidden inside a SELECT,
# for example: WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x
FORBIDDEN_INSIDE = (exp.DML, exp.DDL, exp.Into, exp.Command)


class UnsafeSQLError(Exception):
    """The SQL is not a single read-only SELECT. Stop: do not retry."""


class InvalidSQLError(Exception):
    """The SQL has a syntax mistake. The LLM may fix it and try again."""


class CannotAnswerError(Exception):
    """The database does not contain the data the question needs."""


class Route(BaseModel):
    """How to answer a question."""

    path: AnalysisPath = "sql"
    frequency: Frequency = "month"  # only used for forecasts
    periods: int | None = None  # None means the user did not say

    # LLMs often send null for details that do not matter. One bad detail must
    # not throw away the path, so replace it with the default.
    @field_validator("frequency", mode="before")
    @classmethod
    def _default_frequency(cls, value: Any) -> Any:
        return value if value in get_args(Frequency) else "month"

    @field_validator("periods", mode="before")
    @classmethod
    def _default_periods(cls, value: Any) -> Any:
        return value if isinstance(value, int) else None


def choose_path(question: str, llm: BaseChatModel) -> Route:
    """Ask the LLM if the question needs SQL only, a forecast or an anomaly check."""
    messages = [SystemMessage(CHOOSE_PATH), HumanMessage(f"Question: {question}")]
    try:
        return Route.model_validate_json(_remove_markdown(ask_llm(llm, messages)))
    except ValidationError:
        return Route()  # an unclear reply: plain SQL is the safest choice


def generate_sql(
    question: str,
    schema: list[TableInfo],
    llm: BaseChatModel,
    path: AnalysisPath = "sql",
    total: int | None = None,
) -> str:
    """Ask the LLM to write a SQL query that answers the question."""
    return _ask_for_sql(_question_messages(question, schema, path, total), llm)


def fix_sql(
    question: str,
    schema: list[TableInfo],
    sql: str,
    error: str,
    llm: BaseChatModel,
    path: AnalysisPath = "sql",
    total: int | None = None,
) -> str:
    """Show the LLM its failed query and the error, and ask for a corrected one."""
    messages = [
        *_question_messages(question, schema, path, total),
        AIMessage(sql),
        # An error can quote a value from the table.
        HumanMessage(FIX_SQL.format(error=Masker().hide_in_text(error))),
    ]
    return _ask_for_sql(messages, llm)


def _question_messages(
    question: str, schema: list[TableInfo], path: AnalysisPath, total: int | None
) -> list[BaseMessage]:
    """Build the messages that ask for a query."""
    return [
        SystemMessage(GENERATE_SQL + FETCH_RULES[path]),
        HumanMessage(
            f"Schema:\n{format_schema(schema, total)}\n\nQuestion: {question}"
        ),
    ]


def _ask_for_sql(messages: list[BaseMessage], llm: BaseChatModel) -> str:
    """Send the messages and return only the SQL from the reply."""
    reply = ask_llm(llm, messages)
    if reply.startswith(CANNOT_ANSWER):
        raise CannotAnswerError(reply.removeprefix(CANNOT_ANSWER).strip())
    return _remove_markdown(reply)


def _remove_markdown(reply: str) -> str:
    """Return the SQL inside a ```sql block, or the whole reply if there is none."""
    block = re.search(r"```(?:\w+)?\s*(.*?)```", reply, re.DOTALL)
    return (block.group(1) if block else reply).strip()


def validate_sql(sql: str) -> str:
    """Return the SQL if it is one read-only SELECT, otherwise raise an error."""
    try:
        parsed = sqlglot.parse(sql, read="sqlite")
    except SqlglotError as error:
        raise InvalidSQLError(_syntax_message(error)) from error

    statements = [statement for statement in parsed if statement is not None]
    if not statements:
        raise InvalidSQLError("The query is empty.")
    if len(statements) > 1:
        raise UnsafeSQLError("Only one SQL statement is allowed at a time.")

    query = statements[0]
    if not isinstance(query, exp.Query) or query.find(*FORBIDDEN_INSIDE):
        raise UnsafeSQLError("Only SELECT queries are allowed.")
    return sql.strip()


def tables_used(sql: str) -> list[str]:
    """Return the names of the tables that a checked query reads."""
    query = sqlglot.parse_one(sql, read="sqlite")
    # Names defined by the query itself (WITH x AS ...) are not real tables.
    own_names = {cte.alias for cte in query.find_all(exp.CTE)}
    return sorted({table.name for table in query.find_all(exp.Table)} - own_names)


def check_not_mixed(sql: str, question: str) -> None:
    """Refuse to stack unrelated tables into one data set for the ML code.

    The prompt forbids this too, but LLMs do not always follow a prompt. It is
    allowed if the user named the tables, such as sales_2024 and sales_2025.
    """
    if sqlglot.parse_one(sql, read="sqlite").find(exp.SetOperation) is None:
        return
    unnamed = [t for t in tables_used(sql) if t.lower() not in question.lower()]
    if unnamed and len(tables_used(sql)) > 1:
        raise InvalidSQLError(
            "Do not combine different tables with UNION. "
            "Use only the one table that fits best, without UNION."
        )


def _syntax_message(error: SqlglotError) -> str:
    """Turn a parser error into one short line."""
    if isinstance(error, ParseError) and error.errors:
        first = error.errors[0]
        # Drop the parser's internal token details from the end.
        problem = first["description"].split(" but got <Token")[0]
        return (
            f"SQL syntax error at line {first['line']}, "
            f"column {first['col']}: {problem}"
        )
    return "SQL syntax error: the query could not be read. Check the quotes."


class Answer(BaseModel):
    """The final reply about a query result."""

    summary: str
    chart_type: ChartType


def write_answer(
    question: str, sql: str, result: QueryResult, llm: BaseChatModel
) -> Answer:
    """Ask the LLM for a one-line summary and the best chart type."""
    if not result.rows:
        return Answer(summary="No matching data was found.", chart_type="table")

    masker = Masker()
    rows = format_result(result, masker, _source_columns(sql))
    prompt = f"Question: {question}\n\nSQL:\n{sql}\n\n{rows}"
    try:
        reply = ask_llm(llm, [SystemMessage(WRITE_ANSWER), HumanMessage(prompt)])
        answer = Answer.model_validate_json(_remove_markdown(reply))
    except (LLMError, ValidationError):
        # The rows are already correct, so do not lose them over a bad summary.
        count = len(result.rows)
        summary = f"The query returned {count} row{'s' if count != 1 else ''}."
        return Answer(summary=summary, chart_type="table")

    answer.summary = masker.restore(answer.summary)
    if not _can_chart(result):
        answer.chart_type = "table"
    elif _is_over_time(result):
        answer.chart_type = "line"  # LLMs often choose bar here
    return answer


def _source_columns(sql: str) -> dict[str, list[str]]:
    """Return the original columns behind each renamed column of a query."""
    query = sqlglot.parse_one(sql, read="sqlite")
    return {
        alias.alias: [column.name for column in alias.find_all(exp.Column)]
        for alias in query.find_all(exp.Alias)
    }


def _can_chart(result: QueryResult) -> bool:
    """A chart needs several rows, a label column and a number column."""
    has_number = any(
        isinstance(value, (int, float)) for row in result.rows for value in row.values()
    )
    return len(result.rows) > 1 and len(result.columns) > 1 and has_number


def _is_over_time(result: QueryResult) -> bool:
    """True if the first column holds dates or years in increasing order."""
    first = [str(row[result.columns[0]]) for row in result.rows]
    is_dates = all(DATE.fullmatch(value) for value in first)
    return is_dates and all(a < b for a, b in zip(first, first[1:]))
