import type { Cell, ResultSet } from "../types";

const numberFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });

export function ResultTable({ result }: { result: ResultSet }) {
  const numeric = result.columns.map((_, col) =>
    result.rows.length > 0 && result.rows.every((row) => row[col] === null || typeof row[col] === "number"),
  );

  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {result.columns.map((c, i) => (
              <th key={c + i} className={numeric[i] ? "num" : undefined}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {result.rows.map((row, r) => (
            <tr key={r}>
              {row.map((cell, i) => (
                <td key={i} className={numeric[i] ? "num" : undefined}>
                  {format(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {result.truncated && (
        <p className="muted small">Showing the first {result.rows.length} rows; the query returned more.</p>
      )}
    </div>
  );
}

function format(cell: Cell): string {
  if (cell === null) return "—";
  if (typeof cell === "number") return numberFormat.format(cell);
  return String(cell);
}
