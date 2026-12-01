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
│   ├── memory.py            # checkpointer: memory or sqlite                  (memory)
│   ├── guardrails.py        # read-only checks + read-only DB sessions        (guardrails)
│   ├── observability.py     # tracing: none, Phoenix or LangSmith             (monitoring)
│   ├── config.py            # all settings from .env
│   └── sample_db.py         # sample e-commerce database
├── app/                     # thin entrypoints
│   ├── events.py            # turns a run into step events (used by the CLI and the UI)
│   ├── cli.py               # command line
│   ├── studio.py            # LangGraph Studio (langgraph.json)
│   └── agentcore_main.py    # HTTP server for AWS AgentCore / containers / the UI
├── ui/                      # web UI: React + TypeScript + Vite (see ui/README.md)
├── evals/
│   ├── cases.jsonl          # questions + reference SQL                       (evals)
│   └── run_evals.py         # execution-match scoring, saves evals/results/
├── tests/                   # offline tests per layer, scripted fake LLM
├── infra/
│   ├── Dockerfile           # ARM64 image for AgentCore / ECS
│   └── aws/README.md        # step-by-step AWS deployment
├── .env.example
├── langgraph.json
└── pyproject.toml
```

## Setup (Windows)

```powershell
cd "C:\Users\Suriya\OneDrive\Desktop\SQL Agent"
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
copy .env.example .env      # then put your ANTHROPIC_API_KEY in .env
```

Needs Python 3.10+. `pip install -e .` installs the `sql_agent` package from `src/` in editable mode, so code changes apply without reinstalling. Run every command from the project folder.

Optional extras: `".[aws]"` (AgentCore + Bedrock models), `".[sqlite-memory]"` (memory that survives restarts), `".[postgres]"`, `".[mysql]"`.

## Run

```powershell
python -m app.cli                                              # interactive; follow-ups keep context
python -m app.cli "Which 5 product categories made the most revenue in 2025?"
```

With no `DATABASE_URL`, the first run creates `data/business.db`: 300 customers, 25 products and 2,500 orders from 2024 to 2025.

### Web UI

Two terminals, both from the project folder (Node.js 22.12+ needed for the UI):

```powershell
# terminal 1: the agent
pip install -e ".[aws]"
python -m app.agentcore_main          # http://127.0.0.1:8080

# terminal 2: the UI
cd ui
npm install
npm run dev                           # open http://localhost:5173
```

The UI shows each step live: the schema read, every SQL attempt, errors and retries, then the summary, the data table and the SQL. Details are in [ui/README.md](ui/README.md).

## Test, evaluate, debug

```powershell
pytest -q                     # 48 offline tests, no API key needed
cd ui; npm test; cd ..        # 15 UI tests
python -m evals.run_evals     # real model on 8 known questions; prints pass rate + attempts
langgraph dev                 # LangGraph Studio: watch the retry loop step by step
```

**Tests** check the code. **Evals** check the agent's answers. Run evals after every prompt or model change. An eval passes when the agent's final SQL returns the same data as the reference SQL; extra columns, column order and small rounding differences are allowed. The cases target the sample SQLite database, so write your own `cases.jsonl` for your real database.

### Tracing (see what the agent did, step by step)

Set `TRACING` in `.env`. It's the only switch.

**Arize Phoenix** (open source, runs on your own machine, nothing leaves it):

```powershell
pip install -e ".[phoenix,phoenix-server]"
python -m phoenix.server.main serve      # terminal 1: Phoenix UI at http://localhost:6006
# .env: TRACING=phoenix
python -m app.cli "Orders by channel?"   # terminal 2: then open the sql-agent project in Phoenix
```

**LangSmith** (hosted by LangChain): set `TRACING=langsmith` and `LANGSMITH_API_KEY=...` in `.env`. No code or extra package needed.

Each trace shows every graph step, the exact prompt and reply of each LLM call, each SQL tool call (failed ones marked), the routing decisions and the timings. Runs are labelled by where they came from (`sql-agent:cli`, `sql-agent:eval`, `sql-agent:agentcore`), and eval runs carry their case id. When an eval fails, filter by that case id to see exactly where it went wrong.

## Your own database

Set `DATABASE_URL` in `.env` to any SQLAlchemy URL and install its driver extra:

```
postgresql+psycopg://readonly_user:pw@host:5432/db     pip install -e ".[postgres]"
mysql+pymysql://readonly_user:pw@host:3306/db          pip install -e ".[mysql]"
```

For large databases, set `INCLUDE_TABLES=orders,customers,...`.

**Safety:** queries must be a single `SELECT`/`WITH`, and write keywords are rejected before execution. SQLite, PostgreSQL and MySQL sessions are switched to read-only, and every query is rolled back. **Still connect as a read-only database user.**

## Deploy to AWS

See [infra/aws/README.md](infra/aws/README.md). In short: `app/agentcore_main.py` serves the AgentCore HTTP contract on port 8080, and you deploy it with the AgentCore CLI or as an ARM64 container (`infra/Dockerfile`).
