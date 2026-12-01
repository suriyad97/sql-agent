import type { AgentEvent, StoredTurn, Turn } from "./types";

export function newTurn(id: string, question: string): Turn {
  return { id, question, status: "running", attempts: [] };
}

/** Rebuild a saved turn by replaying the events that streamed for it. */
export function replayTurn(id: string, stored: StoredTurn): Turn {
  const turn = stored.events.reduce(applyEvent, newTurn(id, stored.question));
  if (turn.status !== "running") return turn;
  return stored.status === "stopped"
    ? { ...turn, status: "stopped" }
    : { ...turn, status: "failed", error: "This answer was interrupted before it finished." };
}

/** Apply one streamed event to a turn. Pure: returns a new turn. */
export function applyEvent(turn: Turn, event: AgentEvent): Turn {
  switch (event.type) {
    case "schema":
      return { ...turn, schema: { tables: event.tables, dialect: event.dialect } };

    case "attempt":
      return { ...turn, attempts: [...turn.attempts, { attempt: event.attempt, sql: event.sql }] };

    case "error":
      return withOutcome(turn, event.attempt, {
        kind: "error",
        errorKind: event.kind,
        message: event.message,
      });

    case "rows": {
      const updated = withOutcome(turn, event.attempt, {
        kind: "rows",
        count: event.rows.length,
        truncated: event.truncated,
      });
      return {
        ...updated,
        result: { columns: event.columns, rows: event.rows, truncated: event.truncated },
      };
    }

    case "no_sql":
      return { ...turn, noSql: event.message };

    case "summary":
      return { ...turn, status: "done", summary: event.summary, finalSql: event.sql || undefined };

    case "failed":
      return { ...turn, status: "failed", error: event.message };
  }
}

/** Called when the stream ends: a turn still running at that point was cut off. */
export function finishTurn(turn: Turn): Turn {
  if (turn.status !== "running") return turn;
  return {
    ...turn,
    status: "failed",
    error: "The connection closed before the agent finished.",
  };
}

function withOutcome(turn: Turn, attempt: number, outcome: Turn["attempts"][number]["outcome"]): Turn {
  // Update the most recent attempt with this number.
  const index = turn.attempts.findLastIndex((a) => a.attempt === attempt);
  if (index === -1) return turn;
  const attempts = turn.attempts.map((a, i) => (i === index ? { ...a, outcome } : a));
  return { ...turn, attempts };
}

/** A short live status line for a running turn. */
export function activity(turn: Turn): string {
  const last = turn.attempts.at(-1);
  if (!turn.schema && !last) return "Reading the database schema…";
  if (!last) return "Writing SQL…";
  if (!last.outcome) return `Running query (attempt ${last.attempt})…`;
  if (last.outcome.kind === "error") return "Fixing the query…";
  return "Writing the summary…";
}
