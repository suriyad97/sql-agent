import { describe, expect, it } from "vitest";
import { activity, applyEvent, finishTurn, newTurn, replayTurn } from "./turn";
import type { AgentEvent, StoredTurn, Turn } from "./types";

const run = (events: AgentEvent[]): Turn => events.reduce(applyEvent, newTurn("1", "q"));

describe("applyEvent", () => {
  it("follows the error-recovery loop to a summary", () => {
    const turn = run([
      { type: "schema", tables: 4, dialect: "sqlite" },
      { type: "attempt", attempt: 1, sql: "SELECT chanel" },
      { type: "error", attempt: 1, kind: "sql_error", message: "no such column: chanel" },
      { type: "attempt", attempt: 2, sql: "SELECT channel" },
      { type: "rows", attempt: 2, columns: ["channel"], rows: [["web"], ["store"]], truncated: false },
      { type: "summary", summary: "Web leads.", sql: "SELECT channel", attempts: 2 },
    ]);
    expect(turn.status).toBe("done");
    expect(turn.attempts.map((a) => a.outcome?.kind)).toEqual(["error", "rows"]);
    expect(turn.attempts[0].outcome).toEqual({ kind: "error", errorKind: "sql_error", message: "no such column: chanel" });
    expect(turn.result?.rows).toHaveLength(2);
    expect(turn.finalSql).toBe("SELECT channel");
    expect(turn.summary).toBe("Web leads.");
  });

  it("records an answer given without SQL", () => {
    const turn = run([
      { type: "no_sql", message: "No marketing data." },
      { type: "summary", summary: "No marketing data.", sql: "", attempts: 0 },
    ]);
    expect(turn.noSql).toBe("No marketing data.");
    expect(turn.finalSql).toBeUndefined();
  });

  it("marks a crash as failed", () => {
    const turn = run([{ type: "failed", message: "RuntimeError: boom" }]);
    expect(turn.status).toBe("failed");
    expect(turn.error).toBe("RuntimeError: boom");
  });
});

describe("finishTurn", () => {
  it("fails a turn whose stream ended early, and leaves finished turns alone", () => {
    expect(finishTurn(newTurn("1", "q")).status).toBe("failed");
    const done = run([{ type: "summary", summary: "ok", sql: "", attempts: 0 }]);
    expect(finishTurn(done)).toBe(done);
  });
});

describe("activity", () => {
  it("describes what the agent is doing", () => {
    expect(activity(newTurn("1", "q"))).toMatch(/schema/);
    const writing = run([{ type: "schema", tables: 1, dialect: "sqlite" }]);
    expect(activity(writing)).toBe("Writing SQL…");
    const runningQuery = applyEvent(writing, { type: "attempt", attempt: 1, sql: "x" });
    expect(activity(runningQuery)).toMatch(/attempt 1/);
    const fixing = applyEvent(runningQuery, { type: "error", attempt: 1, kind: "empty_result", message: "" });
    expect(activity(fixing)).toBe("Fixing the query…");
  });
});

describe("replayTurn", () => {
  const stored = (status: StoredTurn["status"], events: AgentEvent[]): StoredTurn => ({
    question: "Orders by channel?", status, events, created_at: "2026-12-02T10:00:00+00:00",
  });

  it("rebuilds a finished turn exactly as it streamed", () => {
    const events: AgentEvent[] = [
      { type: "schema", tables: 4, dialect: "postgresql" },
      { type: "attempt", attempt: 1, sql: "SELECT channel" },
      { type: "rows", attempt: 1, columns: ["channel"], rows: [["web"]], truncated: false },
      { type: "summary", summary: "Web leads.", sql: "SELECT channel", attempts: 1 },
    ];
    const turn = replayTurn("c1-0", stored("done", events));
    expect(turn).toEqual(events.reduce(applyEvent, newTurn("c1-0", "Orders by channel?")));
    expect(turn.status).toBe("done");
  });

  it("shows a stopped turn as stopped, with the steps it got through", () => {
    const turn = replayTurn("c1-1", stored("stopped", [{ type: "attempt", attempt: 1, sql: "SELECT 1" }]));
    expect(turn.status).toBe("stopped");
    expect(turn.attempts).toHaveLength(1);
  });

  it("marks an interrupted turn as failed", () => {
    const turn = replayTurn("c1-2", stored("failed", []));
    expect(turn.status).toBe("failed");
    expect(turn.error).toMatch(/interrupted/);
  });
});
