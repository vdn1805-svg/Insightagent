"""Checks that ChromaDB and its local search model work on this computer."""

import chromadb
import pytest
from chromadb.config import Settings
from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

MODEL_FILE = ONNXMiniLM_L6_V2.DOWNLOAD_PATH / "onnx" / "model.onnx"

TABLES = {
    "customer_invoices": "customer, date, total amount paid",
    "employees": "name, job title, salary",
    "tracks": "song name, album, length",
}


@pytest.mark.skipif(not MODEL_FILE.exists(), reason="search model not downloaded")
@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # None of these questions contains a word from the right table.
        ("Which buyers spent the most money?", "customer_invoices"),
        ("What do our workers earn?", "employees"),
        ("Find the longest music", "tracks"),
    ],
)
def test_finds_a_table_by_meaning(question: str, expected: str) -> None:
    # Telemetry is off, so ChromaDB sends no usage data to its makers.
    client = chromadb.EphemeralClient(Settings(anonymized_telemetry=False))
    collection = client.get_or_create_collection(
        "setup_test", embedding_function=ONNXMiniLM_L6_V2()
    )
    collection.upsert(
        ids=list(TABLES),
        documents=[f"{name}: {columns}" for name, columns in TABLES.items()],
    )
    found = collection.query(query_texts=[question], n_results=1)
    assert found["ids"] == [[expected]]
