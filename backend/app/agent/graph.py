"""The LangGraph agent: connects the steps from question to answer."""

import sys
from typing import Literal, TypedDict

from langchain_core.language_models import BaseChatModel
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy import Engine

from app import db
from app.agent import nodes
from app.agent.llm import LLMError, get_llm
from app.config import get_settings


MAX_ATTEMPTS = 3  # the first query plus up to 2 fixes


class QueryFailedError(Exception):
    """No working query was found within the allowed tries."""


class AgentState(TypedDict, total=False):
    """The shared notebook: each node reads from it and adds its own result."""

    question: str
    schema: list[db.TableInfo]
    sql: str
    attempts: int
    error: str | None  # why the last query failed, or None if it worked
    result: db.QueryResult
    summary: str
    chart_type: nodes.ChartType


def build_graph(engine: Engine, llm: BaseChatModel) -> CompiledStateGraph:
    """Create the agent for one database and one LLM."""

    def get_schema(state: AgentState) -> AgentState:
        return {"schema": db.get_schema(engine)}

    def generate_sql(state: AgentState) -> AgentState:
        sql = nodes.generate_sql(state["question"], state["schema"], llm)
        return {"sql": sql, "attempts": 1}

    def validate_sql(state: AgentState) -> AgentState:
        # UnsafeSQLError is not caught here, so unsafe SQL stops the agent.
        try:
            return {"sql": nodes.validate_sql(state["sql"]), "error": None}
        except nodes.InvalidSQLError as error:
            return {"error": str(error)}

    def execute_sql(state: AgentState) -> AgentState:
        try:
            return {"result": db.run_query(engine, state["sql"]), "error": None}
        except db.DatabaseError as error:
            return {"error": str(error)}

    def fix_sql(state: AgentState) -> AgentState:
        sql = nodes.fix_sql(
            state["question"], state["schema"], state["sql"], state["error"], llm
        )
        return {"sql": sql, "attempts": state["attempts"] + 1}

    def answer(state: AgentState) -> AgentState:
        reply = nodes.write_answer(
            state["question"], state["sql"], state["result"], llm
        )
        return {"summary": reply.summary, "chart_type": reply.chart_type}

    graph = StateGraph(AgentState)
    steps = [get_schema, generate_sql, validate_sql, execute_sql, fix_sql, answer]
    for step in steps:
        graph.add_node(step.__name__, step)

    graph.add_edge(START, "get_schema")
    graph.add_edge("get_schema", "generate_sql")
    graph.add_edge("generate_sql", "validate_sql")
    graph.add_conditional_edges(
        "validate_sql", _next_step, {"ok": "execute_sql", "fix": "fix_sql", "stop": END}
    )
    graph.add_conditional_edges(
        "execute_sql", _next_step, {"ok": "answer", "fix": "fix_sql", "stop": END}
    )
    graph.add_edge("fix_sql", "validate_sql")  # a fixed query is checked again
    graph.add_edge("answer", END)
    return graph.compile()


def _next_step(state: AgentState) -> Literal["ok", "fix", "stop"]:
    """Decide where to go after a query was checked or run."""
    if state["error"] is None:
        return "ok"
    return "fix" if state["attempts"] < MAX_ATTEMPTS else "stop"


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
    print(f"SQL:\n{state['sql']}\n")
    print(" | ".join(result.columns))
    for row in result.rows[:10]:
        print(" | ".join(str(value) for value in row.values()))
    if len(result.rows) > 10:
        limit_note = " (limit reached, there are more)" if result.truncated else ""
        print(f"... {len(result.rows)} rows{limit_note}")
    print(f"\nSummary: {state['summary']}\nChart:   {state['chart_type']}")
    print(f"Tries:   {state['attempts']}")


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
    ) as error:
        print(f"{type(error).__name__}: {error}")
