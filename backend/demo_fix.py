"""Demo: start with a broken query on purpose and watch the agent repair it."""

from app.agent import graph, nodes
from app.agent.llm import get_llm
from app.config import get_settings
from app.db import ensure_database, get_readonly_engine

# Two mistakes: the table is called Customer, and it has no total_spent column.
BROKEN_SQL = "SELECT name, total_spent FROM customers ORDER BY total_spent DESC LIMIT 5"

if __name__ == "__main__":
    # Replace only the first LLM call. The repair uses the real LLM.
    nodes.generate_sql = lambda question, schema, llm, path: BROKEN_SQL
    print(f"Broken first query:\n{BROKEN_SQL}\n\nAfter the agent repaired it:")
    engine = get_readonly_engine(ensure_database())
    llm = get_llm(get_settings())
    graph.print_answer(graph.ask("Which 5 customers spent the most?", engine, llm))
