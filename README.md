# SQL Agent (LangGraph)

Ask a business question in plain English. The agent inspects the database schema, writes SQL, **catches syntax errors and empty results, fixes its own query**, and summarizes the findings.

## Pattern: tool-calling error recovery

```
START -> inspect_schema -> query_generator <---------+
                                |                     | SQL_ERROR / EMPTY_RESULT,
                                | tool call           | attempts left
                                v                     |
                           execute_sql ---------------+
                                |
                                | rows (or out of attempts, or no SQL needed)
                                v
                            summarize -> END
```

`execute_sql` raises on a database error or an empty result. `ToolNode(handle_tool_errors=...)` turns the exception into a `ToolMessage(status="error")` with hints for fixing it, and a conditional edge sends it back to the query generator, up to `MAX_ATTEMPTS`.

## Project layout

Each folder maps to one of the 8 agent building blocks from the playbook.

```text
SQL Agent/
├── src/sql_agent/
│   ├── orchestration.py     # the graph: nodes, edges, retry routing        (control flow)
│   ├── agents/
│   │   ├── query_generator.py   # LLM + execute_sql tool                     (model + instructions)
│   │   └── summarizer.py        # LLM: rows -> business findings
│   ├── tools/
│   │   ├── database.py      # connection, schema inspection, query runner    (tools)
│   │   └── sql.py           # execute_sql tool + self-correction messages
│   ├── prompts/             # query_generator.md, summary.md, failure.md     (instructions)
│   ├── state.py             # typed graph state                               (state)
│   ├── memory.py            # checkpointer: memory, sqlite or postgres        (memory)
│   ├── guardrails.py        # read-only checks + read-only DB sessions        (guardrails)
│   ├── observability.py     # tracing: none, Phoenix or LangSmith             (monitoring)
│   ├── config.py            # all settings from .env
│   └── sample_db.py         # sample e-commerce database
├── app/                     # thin entrypoints
│   ├── events.py            # turns a run into step events (used by the CLI and the UI)
│   ├── conversations.py     # saved conversations for the UI's history
│   ├── cli.py               # command line
│   ├── studio.py            # LangGraph Studio (langgraph.json)
│   └── agentcore_main.py    # HTTP server for AWS AgentCore / containers / the UI
├── ui/                      # web UI: React + TypeScript + Vite (see ui/README.md)
├── evals/
│   ├── cases.jsonl          # questions + reference SQL                       (evals)
│   ├── run_evals.py         # accuracy, row P/R/F1, refusals; saves evals/results/
│   ├── judge.py             # LLM as a judge for the written answers
│   └── judge.md             # the judge's rubric
├── tests/                   # offline tests per layer, scripted fake LLM
├── bruno/                   # Bruno collection: call Bedrock directly (SigV4, AWS profile)
├── infra/
│   ├── Dockerfile           # ARM64 image for AgentCore / ECS
│   └── aws/README.md        # step-by-step AWS deployment
├── .env.example
├── .python-version          # Python version uv uses
├── langgraph.json
├── pyproject.toml           # dependencies and extras
└── uv.lock                  # exact versions; commit it
```

## Setup (Windows)

Uses [uv](https://docs.astral.sh/uv/) (install: `winget install astral-sh.uv`).

```powershell
cd "C:\Users\Suriya\OneDrive\Desktop\SQL Agent"
uv sync                     # creates .venv with the pinned Python (.python-version) + dev tools
copy .env.example .env      # then put your ANTHROPIC_API_KEY in .env
```

`uv sync` installs the exact versions in `uv.lock`, and the `sql_agent` package from `src/` in editable mode, so code changes apply without reinstalling. Prefix commands with `uv run` (no need to activate `.venv`). Run every command from the project folder.

Optional extras: `aws` (AgentCore + Bedrock models), `sqlite-memory` (memory that survives restarts), `postgres`, `mysql`, `phoenix`, `phoenix-server`. `uv sync` installs exactly what you list, so name every extra you want each time:

```powershell
uv sync --extra aws --extra phoenix
```

Add a new dependency with `uv add <package>` (it updates `pyproject.toml` and `uv.lock`; commit both).

## Run

```powershell
uv run python -m app.cli                                       # interactive; follow-ups keep context
uv run python -m app.cli "Which 5 product categories made the most revenue in 2025?"
```

With no `DATABASE_URL`, the first run creates `data/business.db`: 300 customers, 25 products and 2,500 orders from 2024 to 2025.

### Web UI

Two terminals, both from the project folder (Node.js 22.12+ needed for the UI):

```powershell
# terminal 1: the agent
uv sync --extra aws
uv run python -m app.agentcore_main   # http://127.0.0.1:8080

# terminal 2: the UI
cd ui
npm install
npm run dev                           # open http://localhost:5173
```

The UI shows each step live: the schema read, every SQL attempt, errors and retries, then the summary, the data table and the SQL. Details are in [ui/README.md](ui/README.md).

### Saved conversations

Every question is saved with the steps that streamed for it, so the **History** sidebar can reopen any past conversation exactly as it looked, and follow-up questions keep their context after a restart. Two settings in `.env`:

| Setting | What it stores |
|---|---|
| `APP_DATABASE_URL` | The app's own database: the conversation history (`conversations`, `turns`), and the agent's memory when `CHECKPOINTER=postgres`. Empty = `data/app.db`. |
| `CHECKPOINTER=postgres` | What the model remembers for follow-ups, in the same database (`uv sync --extra postgres-memory`). |

In AWS this is a separate database (`agent_app`) on the same RDS instance, with its own login that can't read the business data. The agent's read-only login can't read the conversations either. Deleting a conversation in the UI removes both its history and the agent's memory of it.

There is no sign-in yet: anyone who can reach the agent can read and delete every saved conversation. Add authentication (e.g. Amazon Cognito) before exposing it beyond your own machine.

## Test, evaluate, debug

```powershell
uv run pytest -q                     # 65 offline tests, no API key needed
cd ui; npm test; cd ..               # 24 UI tests
uv run python -m evals.run_evals     # real model on 15 known questions (add --no-judge to skip the judge)
uv run langgraph dev                 # LangGraph Studio: watch the retry loop step by step
```

**Tests** check the code. **Evals** check the agent's answers. Run evals after every prompt or model change. The cases target the sample data (they run on the local SQLite file or the RDS copy), so write your own `cases.jsonl` for your real database.

| Metric | What it tells you |
|---|---|
| **Execution accuracy** | A case passes when the agent's final SQL returns the same data as the reference SQL. Extra columns, column/row order and small rounding differences are allowed. The headline number. |
| **Row precision / recall / F1** | Partial credit on answerable cases. Low precision = extra rows (e.g. a missing filter); low recall = missing rows (e.g. an over-strict filter or wrong LIMIT). |
| **Refusal precision / recall** | 5 cases have no answer in the data and pass only if the agent runs no query. Precision: when it declined, was that right? Recall: of the unanswerable questions, how many did it decline? |
| **Judge** | An LLM grades each written answer against the rows it was based on: `faithful` (no made-up numbers), `answers_question`, `no_overclaiming`. Rubric in `evals/judge.md`. Set `JUDGE_MODEL` to use a different model from the agent: models tend to grade their own writing too kindly. |
| **Attempts, seconds** | Efficiency: how often it needed to retry, and how long each question took. |

Every run is saved to `evals/results/<timestamp>.json` with each case's SQL, answer, scores and the judge's reasons for any failed criterion.

### Tracing (see what the agent did, step by step)

Set `TRACING` in `.env`. It's the only switch.

**Arize Phoenix** (open source, runs on your own machine, nothing leaves it):

```powershell
uv sync --extra phoenix --extra phoenix-server
uv run python -m phoenix.server.main serve      # terminal 1: Phoenix UI at http://localhost:6006
# .env: TRACING=phoenix
uv run python -m app.cli "Orders by channel?"   # terminal 2: then open the sql-agent project in Phoenix
```

**LangSmith** (hosted by LangChain): set `TRACING=langsmith` and `LANGSMITH_API_KEY=...` in `.env`. No code or extra package needed.

Each trace shows every graph step, the exact prompt and reply of each LLM call, each SQL tool call (failed ones marked), the routing decisions and the timings. Runs are labelled by where they came from (`sql-agent:cli`, `sql-agent:eval`, `sql-agent:agentcore`), and eval runs carry their case id. When an eval fails, filter by that case id to see exactly where it went wrong.

## Your own database

Set `DATABASE_URL` in `.env` to any SQLAlchemy URL and install its driver extra:

```
postgresql+psycopg://readonly_user:pw@host:5432/db     uv sync --extra postgres
mysql+pymysql://readonly_user:pw@host:3306/db          uv sync --extra mysql
```

For large databases, set `INCLUDE_TABLES=orders,customers,...`.

**Safety:** queries must be a single `SELECT`/`WITH`, and write keywords are rejected before execution. SQLite, PostgreSQL and MySQL sessions are switched to read-only, and every query is rolled back. **Still connect as a read-only database user.**

## Deploy to AWS

See [infra/aws/README.md](infra/aws/README.md). In short: `app/agentcore_main.py` serves the AgentCore HTTP contract on port 8080, and you deploy it with the AgentCore CLI or as an ARM64 container (`infra/Dockerfile`).
