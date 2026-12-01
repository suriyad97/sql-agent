import type { Attempt, ErrorKind, Turn } from "../types";

const ERROR_LABEL: Record<ErrorKind, string> = {
  sql_error: "SQL error",
  empty_result: "No rows returned",
  tool_error: "Tool error",
};

/** The agent's work for one question: schema, each SQL attempt and what happened. */
export function Steps({ turn }: { turn: Turn }) {
  return (
    <ol className="steps">
      {turn.schema && (
        <li className="step ok">
          <span className="dot" aria-hidden />
          <div>
            Read the schema <span className="muted">· {turn.schema.tables} tables ({turn.schema.dialect})</span>
          </div>
        </li>
      )}

      {turn.attempts.map((a, i) => (
        <AttemptStep key={i} attempt={a} retry={i > 0} />
      ))}

      {turn.noSql !== undefined && (
        <li className="step ok">
          <span className="dot" aria-hidden />
          <div>Answered without running SQL</div>
        </li>
      )}
    </ol>
  );
}

function AttemptStep({ attempt, retry }: { attempt: Attempt; retry: boolean }) {
  const outcome = attempt.outcome;
  const state = !outcome ? "running" : outcome.kind === "error" ? "bad" : "ok";

  return (
    <li className={`step ${state}`}>
      <span className="dot" aria-hidden />
      <div className="step-body">
        <div>
          {retry ? "Retried with a fixed query" : "Wrote a query"}{" "}
          <span className="muted">· attempt {attempt.attempt}</span>
        </div>
        <pre className="sql">{attempt.sql}</pre>
        {outcome?.kind === "error" && (
          <div className="outcome bad">
            <strong>{ERROR_LABEL[outcome.errorKind]}:</strong> {outcome.message || "no details"}
            <span className="muted"> → sent back to the model to fix</span>
          </div>
        )}
        {outcome?.kind === "rows" && (
          <div className="outcome ok">
            Returned {outcome.count} row{outcome.count === 1 ? "" : "s"}
            {outcome.truncated ? " (more available)" : ""}
          </div>
        )}
      </div>
    </li>
  );
}
