"""The web API: routes that the React frontend calls."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    BackgroundTasks,
    Cookie,
    Depends,
    FastAPI,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import Engine

from app import db, online
from app.accounts import SESSION_SECONDS, AccountError, Accounts, LoginError, User
from app.agent import graph, nodes, predict
from app.agent.llm import LLMError, get_llm
from app.agent.table_search import MANY_TABLES, TableIndex, index_folder
from app.config import BACKEND_DIR, Settings, get_settings
from app.describe import describe_table
from app.eda import TableSummary, summarize_table
from app.history import History, HistoryDetail, HistoryItem
from app.ml.anomalies import AnomalyError
from app.ml.timeseries import TimeSeriesError
from app.upload import MAX_CSV_BYTES, UploadError, UploadResult, load_csv

logger = logging.getLogger("uvicorn.error")  # shows up in the server window

LOGIN_COOKIE = "insightagent_login"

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
    AccountError: 400,
    LoginError: 401,
    online.AccessCodeError: 403,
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


app = FastAPI(title="InsightAgent", lifespan=lifespan)


def _error_text(error: Exception) -> str:
    """Return the message that the user sees."""
    if isinstance(error, BLOCKED):
        return BLOCKED_MESSAGE.format(reason=error)
    return str(error)


async def _send_error(request: Request, error: Exception) -> JSONResponse:
    """Turn one of our errors into a clear JSON reply."""
    content: dict[str, Any] = {"detail": _error_text(error)}
    if isinstance(error, BLOCKED):
        content["blocked"] = True
    return JSONResponse(content, status_code=ERROR_STATUS[type(error)])


for error_class in ERROR_STATUS:
    app.add_exception_handler(error_class, _send_error)


# --- Things the routes need. Tests replace these with fake versions. ---


@lru_cache
def _open_readonly(path: Path) -> Engine:
    """Open each database once and reuse the connection pool."""
    return db.get_readonly_engine(path)


accounts = Accounts(db.DATA_DIR / "accounts")
history = History(accounts)
question_limit = online.QuestionLimit()

LoginToken = Annotated[str | None, Cookie(alias=LOGIN_COOKIE)]


def get_user(token: LoginToken = None) -> User:
    """Return who is logged in, or refuse the request."""
    user = accounts.find_user(token)
    if user is None:
        raise LoginError("Please log in.")
    return user


UserDep = Annotated[User, Depends(get_user)]


def get_database(user: UserDep) -> Path:
    """Return the database of the person who is logged in."""
    return accounts.database(user)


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
    history_id: int | None = None


class TableDescription(BaseModel):
    """What the data panel shows about a table."""

    name: str
    description: str
    row_count: int
    uploaded: bool  # False for the sample data


class AppInfo(BaseModel):
    """What the web page needs to know at the start."""

    demo: bool
    max_upload_mb: int
    needs_access_code: bool  # to create an account
    user: User | None  # who is logged in


class LoginRequest(BaseModel):
    """The login form."""

    email: Annotated[str, Field(max_length=200)]
    password: Annotated[str, Field(max_length=200)]


class RegisterRequest(BaseModel):
    """The form for a new account."""

    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ]
    email: Annotated[str, Field(max_length=200)]
    password: Annotated[str, Field(min_length=8, max_length=200)]
    access_code: Annotated[str, Field(max_length=200)] = ""


# --- Routes. They use "def", not "async def", because the work inside is
# blocking. FastAPI then runs each request in its own thread. ---


@app.get("/info")
def get_info(settings: SettingsDep, token: LoginToken = None) -> AppInfo:
    """Say how the app is set up and who is logged in."""
    size = online.DEMO_CSV_BYTES if settings.demo_mode else MAX_CSV_BYTES
    return AppInfo(
        demo=settings.demo_mode,
        max_upload_mb=size >> 20,
        needs_access_code=bool(settings.access_code.get_secret_value()),
        user=accounts.find_user(token),
    )


@app.post("/auth/register")
def register(
    form: RegisterRequest, settings: SettingsDep, request: Request, response: Response
) -> User:
    """Create an account and log in."""
    online.check_access_code(form.access_code, settings.access_code.get_secret_value())

    def choose_data(count: int) -> Path:
        if settings.demo_mode:
            online.check_demo_accounts(count)
        # The first account gets the tables that were uploaded before there were
        # accounts. Everyone else starts with only the sample data.
        first = count == 0 and not settings.demo_mode
        return db.ensure_database() if first else db.CHINOOK_PATH

    user = accounts.register(form.name, form.email, form.password, choose_data)
    _set_login_cookie(user, request, response)
    return user


@app.post("/auth/login")
def log_in(form: LoginRequest, request: Request, response: Response) -> User:
    """Log in with email and password."""
    user = accounts.check_login(form.email, form.password)
    _set_login_cookie(user, request, response)
    return user


@app.post("/auth/logout", status_code=204)
def log_out(response: Response, token: LoginToken = None) -> None:
    """Log out in this browser."""
    if token:
        accounts.end_session(token)
    response.delete_cookie(LOGIN_COOKIE)


def _set_login_cookie(user: User, request: Request, response: Response) -> None:
    """Remember the login in a cookie that scripts and other sites cannot use."""
    response.set_cookie(
        LOGIN_COOKIE,
        accounts.start_session(user),
        max_age=SESSION_SECONDS,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )


@app.get("/history")
def get_history(user: UserDep) -> list[HistoryItem]:
    """List earlier questions and uploads, the newest first."""
    return history.list(user)


@app.get("/history/{item_id}")
def get_history_item(item_id: int, user: UserDep) -> HistoryDetail:
    """Return an earlier question with its answer. This uses no LLM request."""
    item = history.get(user, item_id)
    if item is None:
        raise HTTPException(404, "This is no longer in your history.")
    return item


@app.delete("/history/{item_id}", status_code=204)
def delete_history_item(item_id: int, user: UserDep) -> None:
    """Delete one line of the history. Uploaded tables are kept."""
    if not history.delete(user, item_id):
        raise HTTPException(404, "This is no longer in your history.")


@app.post("/upload")
def upload_csv(
    file: UploadFile,
    database: DatabaseDep,
    engine: EngineDep,
    index: IndexDep,
    settings: SettingsDep,
    user: UserDep,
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
    detail = {"table": result.table, "row_count": result.row_count}
    history.add(user, "upload", file.filename or result.table, detail)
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
def get_tables(engine: EngineDep) -> list[TableDescription]:
    """List all tables, the uploaded ones first."""
    tables = [
        TableDescription(
            name=table.name,
            description=describe_table(table),
            row_count=table.row_count,
            uploaded=table.name not in db.CHINOOK_TABLES,
        )
        for table in db.get_schema(engine)
    ]
    return sorted(tables, key=lambda table: not table.uploaded)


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
    user: UserDep,
) -> AskResponse:
    """Answer a question with SQL, rows, a summary and a chart type."""
    question_limit.use_one(settings.max_questions_per_day)
    try:
        state = graph.ask(request.question, engine, llm, index)
    except tuple(ERROR_STATUS) as error:
        saved = {"error": _error_text(error), "blocked": isinstance(error, BLOCKED)}
        history.add(user, "question", request.question, saved)
        raise
    answer = AskResponse(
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
    answer.history_id = history.add(
        user, "question", request.question, answer.model_dump(mode="json")
    )
    return answer


# This comes last, so that the routes above win.
if PAGE_FOLDER.exists():
    app.mount("/", StaticFiles(directory=PAGE_FOLDER, html=True), name="page")
