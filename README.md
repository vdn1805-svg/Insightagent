# InsightAgent

An AI data analyst you can chat with. Upload a CSV file, ask a question in plain
English, and get a short answer, a chart, a table and the SQL behind it. It can
also forecast sales and find unusual orders.

[![Tests](https://github.com/vdn1805-svg/insightagent/actions/workflows/tests.yml/badge.svg)](https://github.com/vdn1805-svg/insightagent/actions/workflows/tests.yml)

## Watch the walkthrough

[![InsightAgent answering a question, click to watch the video](docs/walkthrough.jpg)](https://drive.google.com/file/d/1FIWOz3uJ1PNoFFXeUbry0Wbk54YM9vBp/view?usp=sharing)

[Watch the video](https://drive.google.com/file/d/1FIWOz3uJ1PNoFFXeUbry0Wbk54YM9vBp/view?usp=sharing) (under 2 minutes). It shows real answers from the app. The voice
is AI-generated, and waiting times were shortened.

**Status:** All four phases are complete, see the [roadmap](#roadmap).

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
- **Keeps your work.** Create an account to save your files and questions. Earlier
  answers open again without using the LLM.
- **Explains itself.** Each answer has key facts, a chart, and the steps behind it. A
  panel on the right describes every table. There is a light and a dark mode.
- **Works with many tables.** In a large database, it searches for the tables that
  fit your question and shows the LLM only those.
- **Never changes your data.** Only single `SELECT` queries on your own tables can
  run, and slow ones are stopped.
- **Hides personal data from the LLM,** such as emails and phone numbers. You still
  see the real values.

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
    G -- table missing --> T[find_more_tables] --> G
```

The LLM only chooses the path and writes the SQL that fetches the data. The
forecasts, unusual rows and their summaries come from ordinary Python code, so
the LLM cannot invent those numbers.

The LLM sees all tables if there are 20 or fewer. In a larger database,
`get_schema` chooses them with a search, as explained [below](#how-tables-are-found).

An unsafe query, such as `DROP TABLE`, stops the agent immediately. After 3
failed tries, the agent stops with a clear error.

| Part | Technology |
|---|---|
| Agent | LangGraph, LangChain, Groq or Gemini |
| Table search | ChromaDB with a small embedding model that runs on your computer |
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

### How tables are found

This is RAG (retrieval-augmented generation), used on tables instead of documents:

1. Each table gets a short description made of its table and column names. A model
   turns it into numbers, so that texts with a similar meaning are close together.
   The index is updated after each upload.
2. The question is compared with them, and the 5 closest tables are chosen.
3. Tables that these link to are added, because a `JOIN` needs them. So is any table
   that is named in the question.
4. If the LLM misses a table, or its query fails, the agent searches once more, this
   time for 20 tables.

This was measured on a made-up company database with 60 tables. A question counts as
solved only if every table it needs was found. These are the 15 final questions,
which were not used to improve the search:

| Method | Solved | Tables sent | Tokens (estimate) |
|---|---|---|---|
| All tables | 15 of 15 | 60 | 4,531 |
| Keyword search | 6 of 15 | 5 | 346 |
| Keyword search + links | 9 of 15 | 8.9 | 666 |
| Table search | 10 of 15 | 5 | 389 |
| **Table search + links** (used) | **13 of 15** | 11 | 867 |

With a real LLM (`openai/gpt-oss-20b` on Groq), 5 other questions gave the same
answers with the search as with all tables, using 19,123 instead of 40,120 tokens.
One of them needed the second search.

The database and the questions were written for this project, and there are only a
few of them, so expect lower scores on real databases with unclear names.

### How good is the SQL?

[Spider](https://yale-lily.github.io/spider) is a well-known test for text-to-SQL. It has
questions about many databases, each with a correct query. An answer counts only if it
returns the same rows as the correct query.

The first version of the prompt, with `openai/gpt-oss-120b`, answered **33 of 40**
questions correctly:

| Difficulty | Correct |
|---|---|
| Easy | 6 of 7 |
| Medium | 18 of 21 |
| Hard | 5 of 8 |
| Extra hard | 4 of 4 |

The mistakes led to three changes. The LLM now returns only the columns that were asked
for, keeps first and last names in separate columns, and sees all values of category
columns, so that it does not have to guess how a status is spelled.

**Not measured:** the effect of these changes. A full test before and after them did not
fit into the free daily LLM limit, so the score above is for the version without them.

A sample of 40 questions gives only a rough score, which can be off by more than 10
points. Spider's rules are also strict: one extra column makes a useful answer count as
wrong.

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
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

Open `.env`, set `LLM_PROVIDER` to `groq` or `gemini`, and add your API key.

Download the Chinook sample database (1 MB):

```powershell
New-Item -ItemType Directory -Force data
Invoke-WebRequest -UseBasicParsing https://github.com/lerocha/chinook-database/releases/download/v1.4.5/Chinook_Sqlite.sqlite -OutFile data\chinook.sqlite
```

Download the search model (80 MB, needed once). This also tries a first search:

```powershell
.\.venv\Scripts\python.exe -m app.agent.table_search "customer spending"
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

Open http://localhost:5173 and create an account. It is stored only on your computer. The
first account also gets the tables that you uploaded before there were accounts.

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
7. Ask **"What is Helena Holý's email address?"** You see the real address, but the
   LLM only gets the placeholder `[email 1]`.
8. Ask **"Delete all customers"**. The agent refuses, and nothing is changed.

If several of your files could fit, the agent uses the one with the most rows. To
choose another, write its name in the question.

## Run it with Docker

This needs only Docker and the `.env` file from the setup above. From the project folder:

```powershell
docker build -t insightagent .
docker run --rm -p 127.0.0.1:8080:8080 -v insightagent-data:/app/data --env-file backend/.env insightagent
```

Open http://localhost:8080. The image is a 640 MB download, and takes 2.5 GB on the
disk. Accounts and uploads are kept in the Docker volume `insightagent-data`. They are
separate from the ones you create without Docker.

## Put it online

[docs/deploy.md](docs/deploy.md) explains it step by step for Google Cloud Run. Three
settings in `.env.example` protect the app, and all of them are off by default:

| Setting | What it does |
|---|---|
| `ACCESS_CODE` | People need this code to create an account |
| `MAX_QUESTIONS_PER_DAY` | Limits the questions of all visitors together |
| `DEMO_MODE` | Keeps uploads small and allows at most 50 accounts |

## Run the tests

From the `backend` folder:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The tests use a fake LLM and temporary databases, so they are free and need no
API key. Without the search model, 4 of them are skipped. The frontend has no automated tests yet.
GitHub runs the tests and builds the web page after every push.

## Measure the table search

From the `backend` folder:

```powershell
.\.venv\Scripts\python.exe -m evals.table_search --details   # free, no API key needed
.\.venv\Scripts\python.exe -m evals.agent_search            # about 30 LLM requests
```

You can also search the 60-table database yourself:

```powershell
.\.venv\Scripts\python.exe -m samples.make_big_company
.\.venv\Scripts\python.exe -m app.agent.table_search "Which vans cost the most to fix?" data\big_company.sqlite
```

## Measure the SQL with Spider

From the `backend` folder:

```powershell
.\.venv\Scripts\python.exe -m evals.spider_data             # download, 206 MB
.\.venv\Scripts\python.exe -m evals.spider practice my-test # 40 questions
.\.venv\Scripts\python.exe -m evals.spider practice         # show the scores again
```

Each question uses at least one LLM request. At the limit of a free plan, the program waits
and goes on by itself. You can stop it with Ctrl+C, and the same command continues later.

## Compare the forecasting models with MLflow

MLflow keeps the settings and errors of each comparison, so that you can see whether a
change helped. From the `backend` folder:

```powershell
.\.venv\Scripts\python.exe -m evals.track_models "what you changed"
.\.venv\Scripts\python.exe -m mlflow ui --backend-store-uri sqlite:///data/mlflow.db --port 5001
```

Open http://127.0.0.1:5001 and choose the experiment `sales-forecast`.

## API

Open http://127.0.0.1:8000/docs while the backend is running to try each route. Use
`/auth/register` or `/auth/login` first, because most routes need a login.

| Route | What it does |
|---|---|
| `POST /upload` | Loads a CSV file into a table |
| `GET /info` | Says how the app is set up and who is logged in |
| `POST /auth/register`, `/auth/login`, `/auth/logout` | Create an account, log in and log out |
| `GET /history` | Lists your earlier questions and uploads |
| `GET /history/{id}`, `DELETE /history/{id}` | Opens or removes one of them |
| `GET /tables` | Lists the tables with a description |
| `GET /eda/{table}` | Returns the summary of a table |
| `POST /ask` | Takes `{"question": "..."}` and returns `path`, `sql`, `rows`, `truncated`, `summary`, `chart_type`, `attempts`, `notes`, `forecast`, `tables_used`, `tables_read`, `table_count` and `history_id` |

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

These commands use their own database, `data/insightagent.sqlite`, and not the one of your
account. The three `app.ml` commands use the sample file and need no API key.

## Project structure

```
backend/
  app/
    main.py            API routes
    db.py              database helpers
    guard.py           stops slow queries, and tables or functions that are not allowed
    upload.py          CSV upload
    eda.py             table summaries
    config.py          settings from .env
    accounts.py        register, log in, and one database for each account
    history.py         saved questions, answers and uploads
    describe.py        explains each table in plain English
    online.py          access code, question limit and demo mode
    agent/graph.py     the LangGraph graph and the retry loop
    agent/nodes.py     what each step does, including the SQL safety check
    agent/prompts.py   all prompts
    agent/privacy.py   hides personal data from the LLM
    agent/table_search.py  finds the tables that fit a question
    agent/words.py     turns names like InvoiceLine into words
    agent/llm.py       connection to Groq or Gemini
    agent/predict.py   connects the agent to the ML code
    ml/timeseries.py   rows to one total per day, week or month
    ml/baseline.py     the simple forecast that others must beat
    ml/xgboost_model.py, ml/prophet_model.py
    ml/evaluate.py     scores a model on past data
    ml/forecast.py     compares the models and uses the best
    ml/explain.py      SHAP reasons
    ml/anomalies.py    unusual rows
  evals/               measures the SQL, the table search and the forecasting models
  samples/             CSV files to try, and the 60-table database
  tests/
frontend/
  src/                 the React app
docs/deploy.md         how to put it online
Dockerfile             the web page and the backend in one image
.github/workflows/     runs the tests on GitHub
```

## Safety and privacy

Every query passes several checks, so that one mistake is not enough to cause harm:

| Check | What it stops |
|---|---|
| SQL parser | Anything except one `SELECT` statement |
| Read-only connection | Every change to the data |
| List of allowed tables and functions | Internal tables such as `sqlite_master`, and risky functions |
| Limits | Queries over 10 seconds, values over 1 MB and results over about 50 MB |

What goes to the LLM provider:

- **Sent:** your question, table and column names, 3 sample rows from each table the
  LLM sees, all values of text columns with up to 10 repeating values, such as a city
  or a status, and up to 30 rows of each SQL result. Columns whose names say that they
  are about people are not listed this way. Rows used for forecasts and
  unusual-row checks stay on your computer.
- **Hidden first:** emails, phone numbers, bank cards, Aadhaar and PAN numbers, and
  columns whose names say that they hold addresses, birth dates, passwords or ID
  numbers.
- **Not hidden:** people's names, personal data that you type in a question, and
  personal data in a column with an unclear name. So do not upload private data.

The table search runs on your computer and sends nothing.

Accounts:

- Each account has its own database file, so people cannot see each other's data.
- Passwords are stored only as scrypt hashes, and login tokens only as SHA-256 hashes.
- The login is kept in a cookie that scripts and other websites cannot use. It ends after
  30 days, or when you log out.
- After 10 wrong passwords for an email, logging in is blocked for 15 minutes.
- Your files, questions and answers are stored unencrypted in `backend/data/accounts`.
  Whoever can open this folder can read them.
- By default, anyone who can reach the app can create an account. Read
  [Put it online](#put-it-online) before you share it.

## Known limits

- A forgotten password cannot be reset yet, and email addresses are not checked.
- The history keeps the last 100 questions and 100 uploads, with up to 100 rows for each
  answer. Removing an upload from the history does not delete its table.
- A query can run without errors and still answer the wrong question. Open **Show
  SQL** to check important answers.
- The table search can miss a table. If an answer uses the wrong ones, write the name
  of the right table in your question.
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
- [x] **Phase 3:** RAG over table schemas and more SQL safety rules
- [x] **Phase 4:** a first test on the Spider benchmark, Docker, MLflow, CI and a
  deployment guide. Possible next step: the full Spider test

The sample data is the [Chinook database](https://github.com/lerocha/chinook-database).
