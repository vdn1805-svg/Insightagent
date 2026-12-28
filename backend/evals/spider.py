"""Asks the agent questions from the Spider benchmark and scores its SQL.

Run it from the backend folder, after python -m evals.spider_data:
python -m evals.spider final before      asks the 100 final questions, named "before"
python -m evals.spider final             only shows the scores of all saved runs

Free LLM plans allow few requests per day. The program then waits, and every answer is
saved at once, so you can stop it and start it again later.
"""

import json
import re
import sqlite3
import sys
import time
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from itertools import permutations
from pathlib import Path
from typing import Any, get_args

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app import db
from app.agent.graph import QueryFailedError, ask
from app.agent.llm import LLMError, get_llm
from app.agent.nodes import CannotAnswerError, UnsafeSQLError
from app.agent.prompts import CHOOSE_PATH, WRITE_ANSWER
from app.config import get_settings
from evals.spider_data import FOLDER, Part, Question, database_path, load_questions

RUNS = FOLDER / "runs"
MAX_SECONDS = 60  # for the correct query, which can be slow too
MAX_COLUMNS_TO_REORDER = 6
LEVELS = ("easy", "medium", "hard", "extra hard")
Rows = list[tuple]


class SqlOnlyLLM(BaseChatModel):
    """Saves requests: only the SQL steps go to the real LLM.

    The benchmark measures the SQL, so the path and the summary get a fixed reply.
    """

    inner: BaseChatModel

    @property
    def _llm_type(self) -> str:
        return "sql-only"

    def _generate(self, messages: list[BaseMessage], *args, **kwargs) -> ChatResult:
        fixed = {
            CHOOSE_PATH: '{"path": "sql"}',
            WRITE_ANSWER: '{"summary": "", "chart_type": "table"}',
        }
        reply = fixed.get(messages[0].text)
        message = AIMessage(reply) if reply else self.inner.invoke(messages)
        return ChatResult(generations=[ChatGeneration(message=message)])


def run_sql(path: Path, sql: str) -> Rows:
    """Run a query on a read-only connection and return all rows."""
    uri = f"{path.as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        # Some Spider databases contain text that is not valid UTF-8.
        connection.text_factory = lambda data: data.decode("utf-8", errors="replace")
        deadline = time.monotonic() + MAX_SECONDS
        connection.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
        return connection.execute(sql).fetchall()


def same_result(found: Rows, correct: Rows, in_order: bool) -> bool:
    """Compare two results. The order of the columns does not matter."""
    if len(found) != len(correct):
        return False
    if not correct:
        return True
    width = len(correct[0])
    if len(found[0]) != width:
        return False
    found, correct = _clean(found), _clean(correct)
    as_is = tuple(range(width))
    orders = permutations(as_is) if width <= MAX_COLUMNS_TO_REORDER else [as_is]
    return any(_matches(found, correct, order, in_order) for order in orders)


def _matches(
    found: Rows, correct: Rows, order: tuple[int, ...], in_order: bool
) -> bool:
    """Compare the rows, with the columns of the found rows in this order."""
    moved = [tuple(row[i] for i in order) for row in found]
    return moved == correct if in_order else Counter(moved) == Counter(correct)


def _clean(rows: Rows) -> Rows:
    """Round decimals, because 0.1 + 0.2 is not exactly 0.3 in a computer."""
    return [tuple(round(v, 4) if isinstance(v, float) else v for v in r) for r in rows]


def is_correct(question: Question, sql: str) -> bool:
    """Return True if the query gives the same rows as Spider's correct query."""
    path = database_path(question.database)
    in_order = "order by" in question.correct_sql.lower()
    correct = run_sql(path, question.correct_sql)
    try:
        return same_result(run_sql(path, sql), correct, in_order)
    except sqlite3.Error:
        return False


def answer(question: Question, llm: BaseChatModel) -> dict[str, Any]:
    """Let the agent answer one question, and return everything worth saving."""
    engine = db.get_readonly_engine(database_path(question.database))
    record = {"number": question.number, "difficulty": question.difficulty}
    try:
        state = ask(question.text, engine, llm)
    except (CannotAnswerError, QueryFailedError, UnsafeSQLError, db.DatabaseError) as e:
        problem = f"{type(e).__name__}: {e}"
        return {**record, "sql": "", "attempts": 0, "correct": False, "error": problem}
    finally:
        engine.dispose()
    correct = is_correct(question, state["sql"])
    return {
        **record,
        "sql": state["sql"],
        "attempts": state["attempts"],
        "correct": correct,
        "error": "",
    }


def run(part: Part, name: str, llm: BaseChatModel, wait: Callable = time.sleep) -> None:
    """Ask every question that this run has not asked yet."""
    path = RUNS / f"{part}-{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {record["number"] for record in read_run(path)}
    for question in load_questions(part):
        if question.number in done:
            continue
        record = _answer_when_possible(question, SqlOnlyLLM(inner=llm), wait)
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
        print("ok  " if record["correct"] else "miss", question.text, flush=True)


def _answer_when_possible(
    question: Question, llm: BaseChatModel, wait: Callable
) -> dict[str, Any]:
    """Wait and try again as long as the LLM's usage limit is reached."""
    while True:
        try:
            return answer(question, llm)
        except LLMError as error:
            if "usage limit" not in str(error):
                raise
            minutes = re.search(r"about (\d+) minutes", str(error))
            wait(60 * int(minutes.group(1)) if minutes else 60)


def read_run(path: Path) -> list[dict[str, Any]]:
    """Return the saved answers of a run."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def print_scores(part: Part) -> None:
    """Show the share of correct answers of every saved run, by difficulty."""
    print(f"{'Run':<22}{'All':>12}" + "".join(f"{level:>13}" for level in LEVELS))
    for path in sorted(RUNS.glob(f"{part}-*.jsonl")):
        records = read_run(path)
        groups = [records]
        groups += [[r for r in records if r["difficulty"] == lev] for lev in LEVELS]
        cells = [f"{sum(r['correct'] for r in g)}/{len(g)}" for g in groups]
        name = path.stem.removeprefix(f"{part}-")
        print(f"{name:<22}{cells[0]:>12}" + "".join(f"{c:>13}" for c in cells[1:]))
        fixed = [r for r in records if r["attempts"] > 1]
        good = sum(r["correct"] for r in fixed)
        print(f"  repaired its own query: {len(fixed)} times, {good} then correct")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[1] not in get_args(Part):
        sys.exit("Usage: python -m evals.spider practice|final [name of the run]")
    if not FOLDER.exists():
        sys.exit("Download Spider first: python -m evals.spider_data")
    if len(sys.argv) == 3:
        run(sys.argv[1], sys.argv[2], get_llm(get_settings()))
    print_scores(sys.argv[1])
