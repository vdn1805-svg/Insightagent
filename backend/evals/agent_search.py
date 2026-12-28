"""Asks the real LLM the same questions with all tables and with the table search.

Run it from the backend folder: python -m evals.agent_search
It uses about 30 LLM requests, and free plans allow only a limited number per day.
"""

import tempfile
import time
from pathlib import Path

from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.language_models import BaseChatModel
from sqlalchemy import Engine

from app import db
from app.agent.graph import QueryFailedError, ask
from app.agent.llm import LLMError, get_llm
from app.agent.nodes import CannotAnswerError
from app.agent.table_search import TableIndex
from app.config import get_settings
from samples.make_big_company import make_database

QUESTIONS = [
    "What is the average yearly salary per department? Show the top 3.",
    "Which 3 suppliers sent us the highest total invoice amount?",
    "How often did our computer systems go down, and for how many minutes in total?",
    # The table search alone misses a table for these two.
    "What are our 3 best selling products by quantity?",
    "Which staff member handled the most customer problems?",
]


def measure(
    question: str, engine: Engine, llm: BaseChatModel, index: TableIndex | None
) -> tuple[str, int]:
    """Return the answer in one line, and the tokens the whole question used."""
    for _ in range(3):
        with get_usage_metadata_callback() as usage:
            try:
                state = ask(question, engine, llm, index)
                rows = [list(row.values()) for row in state["result"].rows[:3]]
                again = ", searched again" if state["searched_again"] else ""
                text = f"[{len(state['schema'])} tables{again}] {rows}"
            except (CannotAnswerError, QueryFailedError) as error:
                text = f"No answer: {error}"
            except LLMError as error:
                if "minute" not in str(error):
                    raise
                time.sleep(60)  # free plans also limit the tokens per minute
                continue
            tokens = sum(u["total_tokens"] for u in usage.usage_metadata.values())
            return text, tokens
    raise LLMError("The LLM usage limit was reached. Try again later.")


def main() -> None:
    """Print both answers for each question, and the total tokens."""
    llm = get_llm(get_settings())
    totals = {"All tables": 0, "Search": 0}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = Path(folder) / "big.sqlite"
        make_database(path)
        engine = db.get_readonly_engine(path)
        index = TableIndex(Path(folder) / "index")
        for question in QUESTIONS:
            print(f"\n{question}")
            for name, used in (("All tables", None), ("Search", index)):
                answer, tokens = measure(question, engine, llm, used)
                totals[name] += tokens
                print(f"  {name:10} {tokens:>6} tokens  {answer}", flush=True)
        engine.dispose()
    print(f"\nTotal tokens: {totals}")


if __name__ == "__main__":
    main()
