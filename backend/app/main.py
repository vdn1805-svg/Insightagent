"""The web API: routes that the React frontend calls."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, StringConstraints
from sqlalchemy import Engine

from app import db
from app.agent import graph, nodes, predict
from app.agent.llm import LLMError, get_llm
from app.agent.table_search import TableIndex, index_folder
from app.config import get_settings
from app.eda import TableSummary, summarize_table
from app.ml.anomalies import AnomalyError
from app.ml.timeseries import TimeSeriesError
from app.upload import MAX_CSV_BYTES, UploadError, UploadResult, load_csv

logger = logging.getLogger("uvicorn.error")  # shows up in the server window

# The address of the React app during development.
FRONTEND_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]

# Which HTTP status each of our errors becomes.
ERROR_STATUS: dict[type[Exception], int] = {
    UploadError: 400,  # the file has a problem
    nodes.UnsafeSQLError: 400,  # the query was not a SELECT
    db.QueryBlockedError: 400,  # it used a table or function that is not allowed
    nodes.CannotAnswerError: 422,  # the data for this question does not exist
    graph.QueryFailedError: 422,  # no working query after all tries
    TimeSeriesError: 422,  # not enough history, or no usable dates
    AnomalyError: 422,  # too few rows, or no numbers to compare
    db.DatabaseError: 500,
    LLMError: 503,  # the LLM is not available
}


BLOCKED = (nodes.UnsafeSQLError, db.QueryBlockedError)
BLOCKED_MESSAGE = (
    "InsightAgent can only read your own tables. This question led to a query that "
    "is not allowed, so nothing was changed. Reason: {reason}"
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Prepare the database when the server starts."""
    db.ensure_database()
    yield


app = FastAPI(title="InsightAgent", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


async def _send_error(request: Request, error: Exception) -> JSONResponse:
    """Turn one of our errors into a clear JSON reply."""
    content: dict[str, Any] = {"detail": str(error)}
    if isinstance(error, BLOCKED):
        detail = BLOCKED_MESSAGE.format(reason=error)
        content = {"detail": detail, "blocked": True}
    return JSONResponse(content, status_code=ERROR_STATUS[type(error)])


for error_class in ERROR_STATUS:
    app.add_exception_handler(error_class, _send_error)


# --- Things the routes need. Tests replace these with fake versions. ---


def get_database() -> Path:
    """Return the path of the working database."""
    return db.DATABASE_PATH


@lru_cache
def _open_readonly(path: Path) -> Engine:
    """Open each database once and reuse the connection pool."""
    return db.get_readonly_engine(path)


def get_engine(path: Annotated[Path, Depends(get_database)]) -> Engine:
    """Return the read-only connection used by every route except /upload."""
    return _open_readonly(path)


def get_chat_model() -> BaseChatModel:
    """Return the LLM chosen in .env."""
    return get_llm(get_settings())


@lru_cache
def _open_index(folder: Path) -> TableIndex:
    """Open each index once, because loading the search model takes a moment."""
    return TableIndex(folder)


def get_table_index(path: Annotated[Path, Depends(get_database)]) -> TableIndex:
    """Return the search index of the working database."""
    return _open_index(index_folder(path))


DatabaseDep = Annotated[Path, Depends(get_database)]
EngineDep = Annotated[Engine, Depends(get_engine)]
IndexDep = Annotated[TableIndex, Depends(get_table_index)]
LLMDep = Annotated[BaseChatModel, Depends(get_chat_model)]


# --- The shape of the data we receive and send ---


class AskRequest(BaseModel):
    """A question in plain English."""

    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
    ]


class AskResponse(BaseModel):
    """The agent's full answer."""

    path: nodes.AnalysisPath
    sql: str
    rows: list[dict[str, Any]]
    truncated: bool  # True if there were more rows than the limit
    summary: str
    chart_type: nodes.ChartType
    attempts: int
    notes: list[str]  # what the ML code changed or left out
    forecast: predict.ForecastDetails | None  # only for forecasts
    tables_used: list[str]  # the tables in the final query
    tables_read: list[str]  # the tables the LLM could choose from
    table_count: int  # how many tables the database has


class TableColumns(BaseModel):
    """A table and its columns (name -> type)."""

    name: str
    columns: dict[str, str]


# --- Routes. They use "def", not "async def", because the work inside is
# blocking. FastAPI then runs each request in its own thread. ---


@app.post("/upload")
def upload_csv(
    file: UploadFile,
    database: DatabaseDep,
    engine: EngineDep,
    index: IndexDep,
    background: BackgroundTasks,
) -> UploadResult:
    """Load a CSV file into a table."""
    # Read one byte past the limit: enough to notice that a file is too big.
    content = file.file.read(MAX_CSV_BYTES + 1)
    result = load_csv(
        database, file.filename or "", content, protected=db.CHINOOK_TABLES
    )
    # This runs after the reply is sent, so the user does not wait for it.
    background.add_task(_update_index, index, engine)
    return result


def _update_index(index: TableIndex, engine: Engine) -> None:
    """Update the search index. A problem here must not break the upload."""
    try:
        index.update(db.get_schema(engine))
    except Exception:  # for example, the search model could not be downloaded
        logger.exception("The table index could not be updated.")


@app.get("/tables")
def get_tables(engine: EngineDep) -> list[TableColumns]:
    """List all tables and their columns."""
    return [
        TableColumns(name=table.name, columns=table.columns)
        for table in db.get_schema(engine)
    ]


@app.get("/eda/{table}")
def get_eda(table: str, engine: EngineDep) -> TableSummary:
    """Summarize one table."""
    if table not in db.list_tables(engine):
        raise HTTPException(404, f"Table '{table}' does not exist.")
    return summarize_table(engine, table)


@app.post("/ask")
def ask_question(
    request: AskRequest, engine: EngineDep, llm: LLMDep, index: IndexDep
) -> AskResponse:
    """Answer a question with SQL, rows, a summary and a chart type."""
    state = graph.ask(request.question, engine, llm, index)
    return AskResponse(
        path=state["route"].path,
        sql=state["sql"],
        rows=state["result"].rows,
        truncated=state["result"].truncated,
        summary=state["summary"],
        chart_type=state["chart_type"],
        attempts=state["attempts"],
        notes=state["notes"],
        forecast=state.get("details"),
        tables_used=nodes.tables_used(state["sql"]),
        tables_read=sorted(table.name for table in state["schema"]),
        table_count=len(state["tables"]),
    )
