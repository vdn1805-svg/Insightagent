# InsightAgent

An AI data analyst you can chat with. Upload a CSV file, ask a question in plain
English, and get a short answer, a chart, a table and the SQL behind it.

**Status:** Phase 1 is complete. See the [roadmap](#roadmap) for what comes next.

## What it does

- **Answers questions with SQL.** An LLM writes the query from your question and
  the database schema.
- **Fixes its own errors.** If a query fails, the error goes back to the LLM, for
  up to 3 tries in total.
- **Reads your CSV files.** Column names are cleaned and the data is loaded into
  SQLite.
- **Summarizes any table (EDA):** row count, column types, missing values and
  basic statistics.
- **Never changes your data by accident.** Only single `SELECT` queries can run.

## How it works

```mermaid
graph LR
    Q([Question]) --> S[get_schema] --> G[generate_sql] --> V[validate_sql]
    V -- ok --> E[execute_sql]
    E -- ok --> A[answer] --> R([Summary, chart, table])
    V -- syntax error --> F[fix_sql]
    E -- query failed --> F
    F --> V
```

An unsafe query, such as `DROP TABLE`, stops the agent immediately. After 3
failed tries, the agent stops with a clear error.

| Part | Technology |
|---|---|
| Agent | LangGraph, LangChain, Groq or Gemini |
| Backend | FastAPI, SQLite, SQLAlchemy, Pandas, sqlglot |
| Frontend | React, Vite, Recharts |

## Setup

You need Python 3.11, Node.js 22.12 or newer, and a free API key from
[Groq](https://console.groq.com/keys) or
[Google AI Studio](https://aistudio.google.com/apikey).

The commands are for Windows PowerShell. Keep the project in a short path, such
as `C:\Projects\insightagent`: installing packages can fail on Windows when a full
path is longer than 260 characters.

### 1. Backend

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open `.env`, set `LLM_PROVIDER` to `groq` or `gemini`, and add your API key.

Download the Chinook sample database (1 MB):

```powershell
New-Item -ItemType Directory -Force data
Invoke-WebRequest -UseBasicParsing https://github.com/lerocha/chinook-database/releases/download/v1.4.5/Chinook_Sqlite.sqlite -OutFile data\chinook.sqlite
```

### 2. Frontend

```powershell
cd ..\frontend
npm install
```

## Run it

Use two terminals. In the first, from the `backend` folder:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --reload-dir app
```

In the second, from the `frontend` folder:

```powershell
npm run dev
```

Open http://localhost:5173.

### Try this

1. Ask **"Which 5 customers spent the most?"** The answer comes from the sample
   music store, and Helena Holý is first with 49.62.
2. Upload `backend\samples\shop_orders.csv` and ask the same question. The agent
   now uses your file, and Sneha is first with 7,566.
3. Ask **"What will the weather be tomorrow?"** The agent says that it does not
   have the data.

## Run the tests

From the `backend` folder:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests use a fake LLM and temporary databases, so they are free and need no
API key. The frontend has no automated tests yet.

## API

Open http://127.0.0.1:8000/docs while the backend is running to try each route.

| Route | What it does |
|---|---|
| `POST /upload` | Loads a CSV file into a table |
| `GET /tables` | Lists the tables and their columns |
| `GET /eda/{table}` | Returns the summary of a table |
| `POST /ask` | Takes `{"question": "..."}` and returns `sql`, `rows`, `truncated`, `summary`, `chart_type` and `attempts` |

## Use it from the terminal

From the `backend` folder:

```powershell
.\.venv\Scripts\python.exe -m app.config                                 # check the settings
.\.venv\Scripts\python.exe -m app.upload samples\coffee_orders.csv       # load a CSV
.\.venv\Scripts\python.exe -m app.eda coffee_orders                      # summarize a table
.\.venv\Scripts\python.exe -m app.agent.graph "Which city spent the most on coffee?"
.\.venv\Scripts\python.exe demo_fix.py                                   # watch it repair a broken query
```

## Project structure

```
backend/
  app/
    main.py            API routes
    db.py              database helpers
    upload.py          CSV upload
    eda.py             table summaries
    config.py          settings from .env
    agent/graph.py     the LangGraph graph and the retry loop
    agent/nodes.py     what each step does, including the SQL safety check
    agent/prompts.py   all prompts
    agent/llm.py       connection to Groq or Gemini
  samples/             CSV files to try
  tests/
frontend/
  src/                 the React app
```

## Safety and privacy

- **Two layers protect the data.** A SQL parser allows only one `SELECT`
  statement, and the agent's database connection is read-only.
- **Some data goes to the LLM provider:** table and column names, 3 sample rows
  from each table, and up to 30 rows of each result. Do not upload private data.
- **There is no login yet**, so run the app only on your own computer.

## Known limits

- A query can run without errors and still answer the wrong question. Open **Show
  SQL** to check important answers.
- Dates in CSV files work best as `2024-05-31`. Other formats are kept as text.
- Leading zeros in number columns are lost: `00123` becomes `123`.
- Uploading a file with the same name replaces the earlier table.
- Free LLM plans limit the requests per minute. If you see "usage limit was
  reached", wait a minute.
- Gemini support is written but has not been tested with a real key yet.

## Roadmap

- [x] **Phase 1:** text-to-SQL agent, CSV upload, EDA, API and web page
- [ ] **Phase 2:** forecasting, anomaly detection and SHAP explanations
- [ ] **Phase 3:** RAG over table schemas and more SQL safety rules
- [ ] **Phase 4:** evaluation on the Spider benchmark, Docker, MLflow, CI and
  deployment

The sample data is the [Chinook database](https://github.com/lerocha/chinook-database).
