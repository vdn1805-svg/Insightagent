"""Measures how often the table search finds every table a question needs.

A question counts as solved only if ALL of its tables are found. If one is missing,
the LLM cannot write the right query.

Run it from the backend folder: python -m evals.table_search
"""

import re
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer

from app import db
from app.agent.prompts import format_schema
from app.agent.table_search import (
    TABLES_TO_FIND,
    TableIndex,
    add_linked_tables,
    choose_tables,
    describe,
)
from evals.questions import FINAL, PRACTICE
from samples.make_big_company import make_database

Search = Callable[[str], list[str]]  # question -> all tables, best first
CHARACTERS_PER_TOKEN = 4  # a common rough estimate for English text


@dataclass
class Score:
    """How well one method did on a list of questions."""

    solved: int
    tables: float  # average number of tables per question
    tokens: float  # average size of their descriptions in the prompt


def keyword_search(tables: list[db.TableInfo]) -> Search:
    """The simple method to compare with: count shared words, rare ones count more."""
    vectorizer = TfidfVectorizer(tokenizer=_words, token_pattern=None, lowercase=False)
    vectors = vectorizer.fit_transform([describe(table) for table in tables])

    def search(question: str) -> list[str]:
        scores = (vectors @ vectorizer.transform([question]).T).toarray().ravel()
        order = sorted(range(len(tables)), key=lambda i: -scores[i])
        return [tables[i].name for i in order]

    return search


def _words(text: str) -> list[str]:
    """Split a text into words, and treat "stores" and "store" as the same."""
    return [word.removesuffix("s") for word in re.findall(r"[a-z]+", text.lower())]


def score(
    search: Search, questions: dict[str, set[str]], tables: list[db.TableInfo]
) -> Score:
    """Ask all questions, and count how many got every table they need."""
    by_name = {table.name: table for table in tables}
    found = {question: search(question) for question in questions}
    sizes = [
        len(format_schema([by_name[name] for name in names])) / CHARACTERS_PER_TOKEN
        for names in found.values()
    ]
    return Score(
        solved=sum(questions[q] <= set(names) for q, names in found.items()),
        tables=sum(map(len, found.values())) / len(questions),
        tokens=sum(sizes) / len(questions),
    )


def build_methods(tables: list[db.TableInfo], index: TableIndex) -> dict[str, Search]:
    """Return the methods to compare."""
    by_keyword = keyword_search(tables)

    def by_meaning(question: str) -> list[str]:
        return [name for name, _ in index.search(question)]

    return {
        "All tables": lambda q: [table.name for table in tables],
        "Keyword search": lambda q: by_keyword(q)[:TABLES_TO_FIND],
        "Keyword + links": lambda q: add_linked_tables(
            by_keyword(q)[:TABLES_TO_FIND], tables
        ),
        "Our search": by_meaning,
        "Our search + links": lambda q: [
            table.name for table in choose_tables(q, tables, index)
        ],
    }


def main() -> None:
    """Print the score tables. With --details, also print every miss."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "big.sqlite"
        make_database(path)
        engine = db.get_readonly_engine(path)
        tables = db.get_schema(engine)
        index = TableIndex(Path(folder) / "index")
        index.update(tables)
        methods = build_methods(tables, index)
        for title, questions in (("Practice", PRACTICE), ("Final", FINAL)):
            print(f"\n{title + ' questions':22}{'Solved':>9}{'Tables':>9}{'Tokens':>9}")
            for name, search in methods.items():
                result = score(search, questions, tables)
                solved = f"{result.solved}/{len(questions)}"
                print(
                    f"{name:22}{solved:>9}{result.tables:>9.1f}{result.tokens:>9.0f}"
                )
            if "--details" in sys.argv:
                _print_misses(questions, methods["Our search + links"])
        engine.dispose()


def _print_misses(questions: dict[str, set[str]], search: Search) -> None:
    """Show which tables were not found."""
    for question, needed in questions.items():
        if missing := needed - set(search(question)):
            print(f"  Missed: {question}  ->  {', '.join(sorted(missing))}")


if __name__ == "__main__":
    main()
