# SQL Agent UI (React + TypeScript + Vite)

A chat-style web UI for the SQL agent. It streams each step as it happens: reading the schema, every SQL attempt, each error and retry, then the summary, the result table and the final SQL. Follow-up questions keep the conversation's context.

## Run it locally

You need Node.js 22.12+ and two terminals, both started from the project folder.

**Terminal 1: the agent**
```powershell
uv sync --extra aws                     # once: adds the AgentCore server package
uv run python -m app.agentcore_main     # serves http://127.0.0.1:8080
```

**Terminal 2: the UI**
```powershell
cd ui
npm install                      # once
npm run dev                      # open http://localhost:5173
```

The dev server forwards `/invocations` and `/ping` to the agent on port 8080, so the browser never needs CORS. To point it at another address, set `AGENT_PROXY_TARGET` (for example `AGENT_PROXY_TARGET=http://127.0.0.1:9000`).

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Development server with hot reload |
| `npm test` | Unit tests (SSE parser, step handling, API client) |
| `npm run typecheck` | TypeScript check |
| `npm run build` | Type check + production build into `dist/` |

## How it talks to the agent

`POST /invocations` with `{"prompt": "...", "stream": true}` and the header
`X-Amzn-Bedrock-AgentCore-Runtime-Session-Id` (one id per conversation). The agent answers with Server-Sent Events, one JSON step per event. The event types are defined in `src/types.ts`, mirroring `app/events.py`. If you change one, change the other.

This is the same endpoint AgentCore Runtime exposes, so the UI works unchanged against a deployed agent.

**Saved conversations.** The agent saves every question with the events that streamed for it. Because AgentCore exposes only `/invocations`, the history uses actions on that endpoint: `{"action": "list_conversations"}`, `{"action": "get_conversation", "conversation_id": "..."}` and `{"action": "delete_conversation", "conversation_id": "..."}`. Reopening a conversation replays its saved events through the same `applyEvent` the live stream uses, so it looks exactly as it did. The open conversation's id is in the address (`#c=<id>`), so a refresh reopens it.

## Layout

```text
ui/src/
├── App.tsx            page: history, conversation, health check, send / stop / new / delete
├── api.ts             fetch + streaming client, saved-conversation actions, session ids, health check
├── sse.ts             Server-Sent Events parser (chunks can split anywhere)
├── turn.ts            applies streamed (or saved) events to a question's state (pure, tested)
├── types.ts           event and state types
├── components/        Sidebar, Steps, TurnView, ResultTable, SummaryText, Composer, CopyButton
└── *.test.ts          vitest unit tests
```

## Deploying (later)

`npm run build` produces static files in `dist/` that can be hosted on Amazon S3 + CloudFront. In production the browser must not call AgentCore with your AWS keys. Add user sign-in (Amazon Cognito) and configure AgentCore Runtime's JWT inbound authorization, then send the user's token with each request. Set `VITE_AGENT_URL` at build time to the agent's URL.
