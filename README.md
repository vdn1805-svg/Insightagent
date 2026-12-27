# InsightAgent

An AI data analyst you can chat with. Upload a CSV file, ask a question in plain
English, and get a short answer, a chart, a table and the SQL behind it. It can
also forecast sales and find unusual orders.

**Status:** Phases 1 and 2 are complete. See the [roadmap](#roadmap) for what comes next.

## What it does

- **Answers questions with SQL.** An LLM writes the query from your question and
  the database schema.
- **Fixes its own errors.** If a query fails, the error goes back to the LLM, for
  up to 3 tries in total.
- **Forecasts totals and counts** by day, week or month. It tests three models on
  your past data, uses the best one, and shows a likely range.
- **Explains its forecasts.** You see how the models compared and, when XGBoost
  is used, the main reasons from SHAP.
- **Finds unusual rows** with Isolation Forest, and says why each one stands out.
- **Reads your CSV files.** Column names are cleaned and the data is loaded into
  SQLite.
- **Summarizes any table (EDA):** row count, column types, missing values and
  basic statistics.
- **Never changes your data by accident.** Only single `SELECT` queries can run.

## How it works

```mermaid
graph LR
    Q([Question]) --> C[choose_path] --> S[get_schema] --> G[generate_sql]
    G --> V[validate_sql]
    V -- ok --> E[execute_sql]
    E -- sql --> A[answer] --> R([Summary, chart, table])
    E -- forecast --> M[make_forecast] --> R
    E -- anomaly --> N[check_anomalies] --> R
    V -- syntax error --> F[fix_sql]
    E -- query failed --> F
    F --> V
```

The LLM only chooses the path and writes the SQL that fetches the data. The
forecasts, unusual rows and their summaries come from ordinary Python code, so
the LLM cannot invent those numbers.

An unsafe query, such as `DROP TABLE`, stops the agent immediately. After 3
failed tries, the agent stops with a clear error.

| Part | Technology |
|---|---|
| Agent | LangGraph, LangChain, Groq or Gemini |
| Machine learning | XGBoost, Prophet, scikit-learn, SHAP |
| Backend | FastAPI, SQLite, SQLAlchemy, Pandas, sqlglot |
| Frontend | React, Vite, Recharts |

### How a forecast is made

1. The rows become one total per day, week or month. Gaps count as 0, and
   incomplete periods at the start or end are left out.
2. Each model forecasts up to 4 past periods, seeing only the data before them.
3. The model with the lowest average error makes the real forecast. XGBoost or
   Prophet must beat the simple baseline by at least 2%, because a smaller win may
   be luck.

These are the scores on the sample file `store_sales.csv`. The error is the total
mistake as a share of the total sales, so lower is better.

| Forecast | Baseline | XGBoost | Prophet | Used |
|---|---|---|---|---|
| 30 days | 40.8% | **39.5%** | 40.7% | XGBoost |
| 8 weeks | **17.9%** | 19.7% | 20.0% | Baseline |
| 3 months | 16.4% | 12.9% | **10.8%** | Prophet |

The sample file is made up, and the model settings were chosen with it, so expect
larger errors on real data.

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
3. Upload `backend\samples\store_sales.csv` and ask **"Predict next month's
   sales"**. The forecast for December 2026 is about 351,737, made with Prophet.
4. Ask **"Forecast sales for the next 30 days"**. XGBoost is used, so you also see
   the reasons.
5. Ask **"Show unusual orders"**. It finds the 8 strange orders hidden in the file.
6. Ask **"What is the salary of each customer?"** The agent says that it does not
   have the data.

If several of your files could fit, the agent uses the one with the most rows. To
choose another, write its name in the question.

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
| `POST /ask` | Takes `{"question": "..."}` and returns `path`, `sql`, `rows`, `truncated`, `summary`, `chart_type`, `attempts`, `notes` and `forecast` |

## Use it from the terminal

From the `backend` folder:

```powershell
.\.venv\Scripts\python.exe -m app.config                                 # check the settings
.\.venv\Scripts\python.exe -m app.upload samples\coffee_orders.csv       # load a CSV
.\.venv\Scripts\python.exe -m app.eda coffee_orders                      # summarize a table
.\.venv\Scripts\python.exe -m app.agent.graph "Which city spent the most on coffee?"
.\.venv\Scripts\python.exe -m app.ml.forecast month                      # compare the models
.\.venv\Scripts\python.exe -m app.ml.explain day                         # SHAP reasons
.\.venv\Scripts\python.exe -m app.ml.anomalies                           # unusual orders
.\.venv\Scripts\python.exe demo_fix.py                                   # watch it repair a broken query
```

The three `app.ml` commands use the sample file and need no API key.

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
    agent/predict.py   connects the agent to the ML code
    ml/timeseries.py   rows to one total per day, week or month
    ml/baseline.py     the simple forecast that others must beat
    ml/xgboost_model.py, ml/prophet_model.py
    ml/evaluate.py     scores a model on past data
    ml/forecast.py     compares the models and uses the best
    ml/explain.py      SHAP reasons
    ml/anomalies.py    unusual rows
  samples/             CSV files to try
  tests/
frontend/
  src/                 the React app
```

## Safety and privacy

- **Two layers protect the data.** A SQL parser allows only one `SELECT`
  statement, and the agent's database connection is read-only.
- **Some data goes to the LLM provider:** table and column names, 3 sample rows
  from each table, and up to 30 rows of each SQL result. Rows used for forecasts
  and unusual-row checks stay on your computer. Do not upload private data.
- **There is no login yet**, so run the app only on your own computer.

## Known limits

- A query can run without errors and still answer the wrong question. Open **Show
  SQL** to check important answers.
- A forecast only knows past totals. It cannot see holidays, price changes or
  promotions, and the likely range is an estimate, not a promise.
- A forecast needs at least 60 days, 52 weeks or 24 months of history. It works
  for one total or count at a time, not for averages or one per product.
- Unusual does not mean wrong: a flagged order can be a real bulk order. The check
  needs at least 50 rows and compares only number columns.
- The first forecast after a start is slow, because the ML libraries must load.
- Dates in CSV files work best as `2024-05-31`. Other formats are kept as text.
- Leading zeros in number columns are lost: `00123` becomes `123`.
- Uploading a file with the same name replaces the earlier table.
- Free LLM plans have limits per minute and per day. Each question uses 2 or 3
  requests, and a plan may allow only 100 a day. The error says how long to wait.
  Groq counts each model separately, so you can also set `LLM_MODEL` in `.env` to
  another one, such as `openai/gpt-oss-20b`.
- Gemini support is written but has not been tested with a real key yet.

## Roadmap

- [x] **Phase 1:** text-to-SQL agent, CSV upload, EDA, API and web page
- [x] **Phase 2:** forecasting, anomaly detection and SHAP explanations
- [ ] **Phase 3:** RAG over table schemas and more SQL safety rules
- [ ] **Phase 4:** evaluation on the Spider benchmark, Docker, MLflow, CI and
  deployment

The sample data is the [Chinook database](https://github.com/lerocha/chinook-database).
