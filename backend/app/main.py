"""The web API: routes that the React frontend calls."""

import logging
import shutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import unquote

from fastapi import (
    BackgroundTasks,
    Cookie,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, StringConstraints
from sqlalchemy import Engine

from app import db, online
from app.agent import graph, nodes, predict
from app.agent.llm import LLMError, get_llm
from app.agent.table_search import MANY_TABLES, TableIndex, index_folder
from app.config import BACKEND_DIR, Settings, get_settings
from app.eda import TableSummary, summarize_table
from app.ml.anomalies import AnomalyError
from app.ml.timeseries import TimeSeriesError
from app.upload import MAX_CSV_BYTES, UploadError, UploadResult, load_csv

logger = logging.getLogger("uvicorn.error")  # shows up in the server window

# The address of the React app during development.
FRONTEND_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]

# The finished web page. It only exists in the Docker image.
PAGE_FOLDER = BACKEND_DIR / "static"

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
    online.WrongPasswordError: 401,
    online.LimitError: 429,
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


SettingsDep = Annotated[Settings, Depends(get_settings)]


def check_password(
    settings: SettingsDep, x_app_password: Annotated[str, Header()] = ""
) -> None:
    """Protect every route, if a password is set."""
    given = unquote(x_app_password)  # the page encodes special characters
    online.check_password(given, settings.app_password.get_secret_value())


app = FastAPI(
    title="InsightAgent", lifespan=lifespan, dependencies=[Depends(check_password)]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-App-Password"],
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


@lru_cache
def _open_readonly(path: Path) -> Engine:
    """Open each database once and reuse the connection pool."""
    return db.get_readonly_engine(path)


def _close_database(path: Path) -> None:
    """Close all connections to a database that will be deleted."""
    _open_readonly(path).dispose()
    shutil.rmtree(index_folder(path), ignore_errors=True)


visitors = online.Visitors(db.DATA_DIR / "visitors", _close_database)
question_limit = online.QuestionLimit()


def get_database(
    settings: SettingsDep,
    request: Request,
    response: Response,
    visitor: Annotated[str | None, Cookie()] = None,
) -> Path:
    """Return the working database. In demo mode, every visitor has their own."""
    if not settings.demo_mode:
        return db.DATABASE_PATH
    # Copy the original, so visitors never get the files of the app's owner.
    new_id, path = visitors.database(visitor, db.CHINOOK_PATH)
    if new_id != visitor:
        response.set_cookie(
            "visitor",
            new_id,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
        )
    return path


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


class AppInfo(BaseModel):
    """What the web page needs to know at the start."""

    demo: bool
    max_upload_mb: int


# --- Routes. They use "def", not "async def", because the work inside is
# blocking. FastAPI then runs each request in its own thread. ---


@app.get("/info")
def get_info(settings: SettingsDep) -> AppInfo:
    """Say how the app is set up."""
    size = online.DEMO_CSV_BYTES if settings.demo_mode else MAX_CSV_BYTES
    return AppInfo(demo=settings.demo_mode, max_upload_mb=size >> 20)


@app.post("/upload")
def upload_csv(
    file: UploadFile,
    database: DatabaseDep,
    engine: EngineDep,
    index: IndexDep,
    settings: SettingsDep,
    background: BackgroundTasks,
) -> UploadResult:
    """Load a CSV file into a table."""
    # Read one byte past the limit: enough to notice that a file is too big.
    content = file.file.read(MAX_CSV_BYTES + 1)
    if settings.demo_mode:
        online.check_upload(database, content)
    result = load_csv(
        database, file.filename or "", content, protected=db.CHINOOK_TABLES
    )
    # This runs after the reply is sent, so the user does not wait for it.
    background.add_task(_update_index, index, engine)
    return result


def _update_index(index: TableIndex, engine: Engine) -> None:
    """Update the search index. A problem here must not break the upload."""
    try:
        tables = db.get_schema(engine)
        if len(tables) > MANY_TABLES:  # with fewer tables, no search is needed
            index.update(tables)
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
    request: AskRequest,
    engine: EngineDep,
    llm: LLMDep,
    index: IndexDep,
    settings: SettingsDep,
) -> AskResponse:
    """Answer a question with SQL, rows, a summary and a chart type."""
    question_limit.use_one(settings.max_questions_per_day)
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


# This comes last, so that the routes above win.
if PAGE_FOLDER.exists():
    app.mount("/", StaticFiles(directory=PAGE_FOLDER, html=True), name="page")
