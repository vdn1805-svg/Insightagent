"""Finds the tables that fit a question, by meaning instead of exact words.

Every table gets a short description. A small model on this computer turns each
description into numbers (an embedding), and ChromaDB stores them on disk.

Try it from the backend folder:
python -m app.agent.table_search "customer spending" data/big_company.sqlite
"""

import sys
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from threading import Lock

import chromadb
from chromadb.config import Settings
from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2
from sqlalchemy import Engine

from app import db
from app.agent.words import to_words

Embed = Callable[[list[str]], list]


class TableIndex:
    """A searchable list of all tables in one database."""

    def __init__(self, folder: Path, embed: Embed | None = None) -> None:
        self._folder = folder
        # The model is downloaded once, the first time it is used (about 80 MB).
        self._embed = embed or ONNXMiniLM_L6_V2()
        self._lock = Lock()  # two uploads at once must not update it together

    @cached_property
    def _tables(self) -> chromadb.Collection:
        """Open the saved index when it is first needed."""
        # Telemetry is off, so ChromaDB sends no usage data to its makers.
        settings = Settings(anonymized_telemetry=False)
        client = chromadb.PersistentClient(self._folder, settings)
        return client.get_or_create_collection(
            "tables", embedding_function=None, metadata={"hnsw:space": "cosine"}
        )

    def update(self, engine: Engine) -> list[str]:
        """Make the index match the database. Return the tables that changed."""
        with self._lock:
            wanted = {table.name: describe(table) for table in db.get_schema(engine)}
            saved = self._tables.get(include=["documents"])
            known = dict(zip(saved["ids"], saved["documents"]))

            # Embedding is the slow part, so do it only for new or changed tables.
            changed = [name for name in wanted if wanted[name] != known.get(name)]
            if changed:
                texts = [wanted[name] for name in changed]
                self._tables.upsert(
                    ids=changed, documents=texts, embeddings=self._embed(texts)
                )
            removed = [name for name in known if name not in wanted]
            if removed:
                self._tables.delete(ids=removed)
        return changed + removed

    def search(self, question: str, count: int = 5) -> list[tuple[str, float]]:
        """Return the closest tables, best first, with a score (1 = same meaning)."""
        available = self._tables.count()
        if not available:
            return []
        found = self._tables.query(
            query_embeddings=self._embed([question]),
            n_results=min(count, available),
            include=["distances"],
        )
        scores = [round(1 - distance, 3) for distance in found["distances"][0]]
        return list(zip(found["ids"][0], scores))


def describe(table: db.TableInfo) -> str:
    """Describe a table in words. It holds names only, never values from the rows."""
    columns = [to_words(name) for name in table.columns]
    # "customer id" says nothing about the table itself, and it makes every table
    # with that column look like the customer table.
    columns = [name for name in columns if name.split()[-1:] != ["id"]]
    return f"{to_words(table.name)}: {', '.join(columns)}"


def index_folder(database: Path) -> Path:
    """Each database has its own index, in a folder next to it."""
    return database.with_suffix(".index")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit('Usage: python -m app.agent.table_search "question" [database file]')
    path = Path(sys.argv[2]) if len(sys.argv) == 3 else db.ensure_database()
    if not path.exists():
        sys.exit(f"The file {path} does not exist.")
    index = TableIndex(index_folder(path))
    print(f"Updated in the index: {len(index.update(db.get_readonly_engine(path)))}")
    for name, score in index.search(sys.argv[1]):
        print(f"{score:.3f}  {name}")
