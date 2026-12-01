import { activity } from "../turn";
import type { Turn } from "../types";
import { CopyButton } from "./CopyButton";
import { ResultTable } from "./ResultTable";
import { Steps } from "./Steps";
import { SummaryText } from "./SummaryText";

export function TurnView({ turn }: { turn: Turn }) {
  const running = turn.status === "running";

  return (
    <article className="turn">
      <div className="question">{turn.question}</div>

      <section className="card">
        <Steps turn={turn} />

        {running && (
          <p className="activity" role="status" aria-live="polite">
            <span className="spinner" aria-hidden /> {activity(turn)}
          </p>
        )}

        {turn.summary && (
          <div className="answer">
            <SummaryText text={turn.summary} />
          </div>
        )}

        {turn.status === "failed" && <p className="banner bad">{turn.error}</p>}
        {turn.status === "stopped" && <p className="banner muted">Stopped.</p>}

        {(turn.result || turn.finalSql) && !running && (
          <div className="extras">
            {turn.result && (
              <details>
                <summary>
                  Data · {turn.result.rows.length} row{turn.result.rows.length === 1 ? "" : "s"}
                </summary>
                <ResultTable result={turn.result} />
              </details>
            )}
            {turn.finalSql && (
              <details>
                <summary>SQL used</summary>
                <div className="sql-block">
                  <pre className="sql">{turn.finalSql}</pre>
                  <CopyButton text={turn.finalSql} label="Copy SQL" />
                </div>
              </details>
            )}
          </div>
        )}
      </section>
    </article>
  );
}
