// Step events streamed by the agent. Mirrors app/events.py; keep the two in sync.

export type ErrorKind = "sql_error" | "empty_result" | "tool_error";
export type Cell = string | number | boolean | null;

export type AgentEvent =
  | { type: "schema"; tables: number; dialect: string }
  | { type: "attempt"; attempt: number; sql: string }
  | { type: "error"; attempt: number; kind: ErrorKind; message: string }
  | { type: "rows"; attempt: number; columns: string[]; rows: Cell[][]; truncated: boolean }
  | { type: "no_sql"; message: string }
  | { type: "summary"; summary: string; sql: string; attempts: number }
  | { type: "failed"; message: string };

export type AttemptOutcome =
  | { kind: "error"; errorKind: ErrorKind; message: string }
  | { kind: "rows"; count: number; truncated: boolean };

export interface Attempt {
  attempt: number;
  sql: string;
  outcome?: AttemptOutcome;
}

export interface ResultSet {
  columns: string[];
  rows: Cell[][];
  truncated: boolean;
}

/** A saved conversation in the history list (app/conversations.py). */
export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  turns: number;
}

/** A saved question with the exact events that streamed for it. */
export interface StoredTurn {
  question: string;
  status: "done" | "failed" | "stopped";
  events: AgentEvent[];
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  turns: StoredTurn[];
}

/** One question and everything the agent did to answer it. */
export interface Turn {
  id: string;
  question: string;
  status: "running" | "done" | "failed" | "stopped";
  schema?: { tables: number; dialect: string };
  attempts: Attempt[];
  noSql?: string;
  result?: ResultSet;
  summary?: string;
  finalSql?: string;
  error?: string;
}
