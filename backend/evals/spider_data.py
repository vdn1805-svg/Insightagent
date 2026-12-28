"""Downloads the Spider benchmark and picks the questions to ask.

Spider (https://yale-lily.github.io/spider) has questions about many databases, each
with a correct SQL query. It was made at Yale University (license CC BY-SA 4.0).

Run it from the backend folder: python -m evals.spider_data
"""

import json
import random
import shutil
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from app.config import BACKEND_DIR

FOLDER = BACKEND_DIR / "data" / "spider"
URL = (
    "https://drive.usercontent.google.com/download"
    "?id=1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J&export=download&confirm=t"
)
Part = Literal["practice", "final"]

# The final questions come from other databases than the practice questions, so
# improving the prompt with the practice questions cannot help by accident.
FILES: dict[Part, str] = {"practice": "train_spider.json", "final": "dev.json"}
SIZES: dict[Part, int] = {"practice": 40, "final": 100}
SEED = 2026

NESTED = ("intersect", "union", "except")
LIKE = 9  # the number that Spider gives to the LIKE operator


@dataclass
class Question:
    """One benchmark question with its correct query."""

    number: int  # its position in the Spider file
    text: str
    database: str
    correct_sql: str
    difficulty: str


def load_questions(part: Part, folder: Path = FOLDER) -> list[Question]:
    """Return the same random questions every time."""
    entries = json.loads((folder / FILES[part]).read_text(encoding="utf-8"))
    chosen = random.Random(SEED).sample(range(len(entries)), SIZES[part])
    return [
        Question(
            number=number,
            text=entries[number]["question"],
            database=entries[number]["db_id"],
            correct_sql=entries[number]["query"],
            difficulty=difficulty(entries[number]["sql"]),
        )
        for number in chosen
    ]


def database_path(name: str, folder: Path = FOLDER) -> Path:
    """Return the SQLite file of a Spider database."""
    return folder / "databases" / f"{name}.sqlite"


def difficulty(sql: dict[str, Any]) -> str:
    """Rate a query as Spider does, by counting the parts it is made of."""
    # In each list, the entries between the tests are "and" / "or".
    lists = (sql["from"]["conds"], sql["where"], sql["having"])
    tests = [test for conditions in lists for test in conditions[::2]]
    words = [word for conditions in lists for word in conditions[1::2]]
    basic = (
        sum(bool(sql[part]) for part in ("where", "groupBy", "orderBy"))
        + (sql["limit"] is not None)
        + max(len(sql["from"]["table_units"]) - 1, 0)
        + words.count("or")
        + sum(test[1] == LIKE for test in tests)
    )
    nested = sum(isinstance(value, dict) for test in tests for value in test[3:5])
    nested += sum(sql[part] is not None for part in NESTED)
    extra = (
        (_count_functions(sql) > 1)
        + (len(sql["select"][1]) > 1)
        + (len(sql["where"]) > 1)
        + (len(sql["groupBy"]) > 1)
    )

    if nested == 0 and basic <= 1 and extra == 0:
        return "easy"
    if nested == 0 and ((extra <= 2 and basic <= 1) or (basic <= 2 and extra < 2)):
        return "medium"
    if nested == 0 and ((extra > 2 and basic <= 2) or (basic == 3 and extra <= 2)):
        return "hard"
    if nested == 1 and basic <= 1 and extra == 0:
        return "hard"
    return "extra hard"


def _count_functions(sql: dict[str, Any]) -> int:
    """Count SUM, COUNT and similar functions. 0 means that there is no function."""
    units = [*sql["select"][1], *sql["where"][::2], *sql["groupBy"]]
    if sql["orderBy"]:
        for unit in sql["orderBy"][1]:
            units += [part for part in (unit[1], unit[2]) if part]
    units += sql["having"]
    return sum(unit[0] != 0 for unit in units)


def download(folder: Path = FOLDER) -> None:
    """Download Spider once (206 MB), and keep only the files that are needed."""
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / "spider_data.zip"
    if not archive.exists():
        partial = archive.with_suffix(".part")
        with urllib.request.urlopen(URL, timeout=60) as reply:
            with partial.open("wb") as file:
                shutil.copyfileobj(reply, file)
        partial.rename(archive)
    with zipfile.ZipFile(archive) as files:
        for name in FILES.values():
            (folder / name).write_bytes(files.read(f"spider_data/{name}"))
        (folder / "databases").mkdir(exist_ok=True)
        needed = {q.database for part in FILES for q in load_questions(part, folder)}
        for name in needed:
            source = f"spider_data/database/{name}/{name}.sqlite"
            database_path(name, folder).write_bytes(files.read(source))


if __name__ == "__main__":
    download()
    for part in FILES:
        questions = load_questions(part)
        databases = {question.database for question in questions}
        print(f"{part}: {len(questions)} questions, {len(databases)} databases")
