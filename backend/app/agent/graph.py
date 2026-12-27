"""The LangGraph agent: connects the steps from question to answer."""

import sys
from typing import Any, Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy import Engine

from app import db
from app.agent import nodes, predict
from app.agent.llm import LLMError, get_llm
from app.config import get_settings
from app.ml.anomalies import AnomalyError, AnomalyResult, find_anomalies
from app.ml.timeseries import BadRowsError, TimeSeries, TimeSeriesError

MAX_ATTEMPTS = 3  # the first query plus up to 2 fixes


class QueryFailedError(Exception):
    """No working query was found within the allowed tries."""


class AgentState(TypedDict, total=False):
    """The shared notebook: each node reads from it and adds its own result."""

    question: str
    route: nodes.Route
    schema: list[db.TableInfo]
    sql: str
    attempts: int
    error: str | None  # why the last query failed, or None if it worked
    result: db.QueryResult
    summary: str
    chart_type: nodes.ChartType
    notes: list[str]  # what the ML code changed or left out

    # Only for forecasts
    series: TimeSeries
    forecast: Any  # an app.ml.forecast.Forecast, which is slow to import
    details: predict.ForecastDetails

    # Only for unusual rows
    anomalies: AnomalyResult


def build_graph(engine: Engine, llm: BaseChatModel) -> CompiledStateGraph:
    """Create the agent for one database and one LLM."""

    def choose_path(state: AgentState) -> AgentState:
        return {"route": nodes.choose_path(state["question"], llm), "notes": []}

    def get_schema(state: AgentState) -> AgentState:
        return {"schema": db.get_schema(engine)}

    def generate_sql(state: AgentState) -> AgentState:
        sql = nodes.generate_sql(
            state["question"], state["schema"], llm, state["route"].path
        )
        return {"sql": sql, "attempts": 1}

    def validate_sql(state: AgentState) -> AgentState:
        # UnsafeSQLError is not caught here, so unsafe SQL stops the agent.
        try:
            sql = nodes.validate_sql(state["sql"])
            if state["route"].path != "sql":
                nodes.check_not_mixed(sql, state["question"])
            return {"sql": sql, "error": None}
        except nodes.InvalidSQLError as error:
            return {"error": str(error)}

    def execute_sql(state: AgentState) -> AgentState:
        route = state["route"]
        limit = db.MAX_ROWS if route.path == "sql" else predict.MAX_ML_ROWS
        try:
            result = db.run_query(engine, state["sql"], limit)
            found: AgentState = {"result": result, "error": None}
            if route.path == "forecast":
                # Checked here, so that the LLM can fix a query with wrong columns.
                found["series"] = predict.read_series(result, route.frequency)
            return found
        except (db.DatabaseError, BadRowsError) as error:
            return {"error": str(error)}
        except TimeSeriesError as error:
            raise TimeSeriesError(_with_tables(error, state["sql"])) from error

    def fix_sql(state: AgentState) -> AgentState:
        sql = nodes.fix_sql(
            state["question"],
            state["schema"],
            state["sql"],
            state["error"],
            llm,
            state["route"].path,
        )
        return {"sql": sql, "attempts": state["attempts"] + 1}

    def answer(state: AgentState) -> AgentState:
        reply = nodes.write_answer(
            state["question"], state["sql"], state["result"], llm
        )
        return {"summary": reply.summary, "chart_type": reply.chart_type}

    def make_forecast(state: AgentState) -> AgentState:
        # Loaded here because it is slow and only needed for forecasts.
        from app.ml import forecast as models

        route, series = state["route"], state["series"]
        horizon, notes = predict.choose_horizon(series, route.frequency, route.periods)
        forecast = models.make_forecast(series, horizon)
        measure = state["result"].columns[1]
        return {
            "forecast": forecast,
            "details": predict.forecast_details(forecast, series, measure),
            "result": predict.forecast_rows(forecast, series.frequency),
            "summary": predict.describe_forecast(forecast, series.frequency, measure),
            "chart_type": "line",
            "notes": [_data_note(state["sql"]), *series.notes, *notes],
        }

    def check_anomalies(state: AgentState) -> AgentState:
        data = state["result"]
        try:
            found = find_anomalies(data.rows)
        except AnomalyError as error:
            raise AnomalyError(_with_tables(error, state["sql"])) from error
        notes = [_data_note(state["sql"])]
        if data.truncated:
            notes.append(f"Only the first {len(data.rows):,} rows were checked.")
        return {
            "anomalies": found,
            "result": predict.anomaly_rows(found),
            "summary": predict.describe_anomalies(found),
            "chart_type": "table",
            "notes": notes,
        }

    graph = StateGraph(AgentState)
    steps = [
        choose_path,
        get_schema,
        generate_sql,
        validate_sql,
        execute_sql,
        fix_sql,
        answer,
        make_forecast,
        check_anomalies,
    ]
    for step in steps:
        graph.add_node(step.__name__, step)

    graph.add_edge(START, "choose_path")
    graph.add_edge("choose_path", "get_schema")
    graph.add_edge("get_schema", "generate_sql")
    graph.add_edge("generate_sql", "validate_sql")
    graph.add_conditional_edges(
        "validate_sql", _next_step, {"ok": "execute_sql", "fix": "fix_sql", "stop": END}
    )
    graph.add_conditional_edges(
        "execute_sql",
        _after_execute,
        {
            "sql": "answer",
            "forecast": "make_forecast",
            "anomaly": "check_anomalies",
            "fix": "fix_sql",
            "stop": END,
        },
    )
    graph.add_edge("fix_sql", "validate_sql")  # a fixed query is checked again
    for last_step in ("answer", "make_forecast", "check_anomalies"):
        graph.add_edge(last_step, END)
    return graph.compile()


def _data_note(sql: str) -> str:
    """Say which tables were used, because the user may have expected another."""
    return f"Data used: {', '.join(nodes.tables_used(sql))}."


def _with_tables(error: Exception, sql: str) -> str:
    """Add the tables to an error, so the user can choose a better one."""
    return (
        f"{error} {_data_note(sql)} "
        "To use another table, write its name in your question."
    )


def _next_step(state: AgentState) -> Literal["ok", "fix", "stop"]:
    """Decide where to go after a query was checked or run."""
    if state["error"] is None:
        return "ok"
    return "fix" if state["attempts"] < MAX_ATTEMPTS else "stop"


def _after_execute(
    state: AgentState,
) -> Literal["sql", "forecast", "anomaly", "fix", "stop"]:
    """If the query worked, follow the path that was chosen at the start."""
    step = _next_step(state)
    return state["route"].path if step == "ok" else step


def ask(question: str, engine: Engine, llm: BaseChatModel) -> AgentState:
    """Run the agent on one question and return everything it found."""
    state = build_graph(engine, llm).invoke({"question": question})
    if state["error"] is not None:
        raise QueryFailedError(
            f"No working query after {state['attempts']} tries. "
            f"Last error: {state['error']}"
        )
    return state


def print_answer(state: AgentState) -> None:
    """Show the agent's answer in the terminal."""
    result = state["result"]
    print(f"Path: {state['route'].path}\n\nSQL:\n{state['sql']}\n")
    print(" | ".join(result.columns))
    for row in result.rows[:10]:
        print(" | ".join(str(value) for value in row.values()))
    if len(result.rows) > 10:
        limit_note = " (limit reached, there are more)" if result.truncated else ""
        print(f"... {len(result.rows)} rows{limit_note}")
    print(f"\nSummary: {state['summary']}\nChart:   {state['chart_type']}")
    print(f"Tries:   {state['attempts']}")
    for note in state["notes"]:
        print(f"Note:    {note}")


if __name__ == "__main__":
    text = " ".join(sys.argv[1:]) or "Which 5 customers spent the most?"
    print(f"Question: {text}\n")
    try:
        database = db.get_readonly_engine(db.ensure_database())
        print_answer(ask(text, database, get_llm(get_settings())))
    except (
        db.DatabaseError,
        LLMError,
        QueryFailedError,
        nodes.CannotAnswerError,
        nodes.UnsafeSQLError,
        TimeSeriesError,
        AnomalyError,
    ) as error:
        print(f"{type(error).__name__}: {error}")
