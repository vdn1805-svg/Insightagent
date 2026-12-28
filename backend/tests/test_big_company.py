"""Tests for the made-up database with 60 tables."""

import sqlite3
from pathlib import Path

import pytest

from app.db import get_readonly_engine, get_schema
from samples.make_big_company import ROWS, make_database


@pytest.fixture(scope="module")
def path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("big") / "big.sqlite"
    make_database(path)
    return path


def test_has_60_filled_tables(path: Path) -> None:
    tables = get_schema(get_readonly_engine(path))
    assert len(tables) == 60
    assert {table.row_count for table in tables} == {ROWS}


def test_every_link_leads_to_a_real_row(path: Path) -> None:
    connection = sqlite3.connect(path)
    broken = connection.execute("PRAGMA foreign_key_check").fetchall()
    connection.close()
    assert broken == []


def test_the_data_is_the_same_every_time(path: Path, tmp_path: Path) -> None:
    make_database(tmp_path / "again.sqlite")
    dumps = []
    for file in (path, tmp_path / "again.sqlite"):
        connection = sqlite3.connect(file)
        dumps.append(list(connection.iterdump()))
        connection.close()
    assert dumps[0] == dumps[1]
