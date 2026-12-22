import { useEffect, useRef, useState } from "react";
import { getEda } from "../api.js";
import { formatValue } from "../format.js";

/** List the tables. Clicking one opens its EDA summary. */
export default function TableList({ tables, openTable, onToggle }) {
  return (
    <section>
      <h2>Tables</h2>
      <ul className="tables">
        {tables.map(({ name }) => {
          const open = name === openTable;
          return (
            <li key={name}>
              <button
                className="table-name"
                aria-expanded={open}
                onClick={() => onToggle(open ? null : name)}
              >
                {name}
              </button>
              {open && <Eda table={name} />}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Eda({ table }) {
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState(null);
  const box = useRef(null);

  useEffect(() => {
    let current = true; // ignore the reply if this table was closed meanwhile
    getEda(table).then(
      (data) => current && setSummary(data),
      (problem) => current && setError(problem.message),
    );
    return () => {
      current = false;
    };
  }, [table]);

  // A new upload is added at the end of the list, so scroll to its summary.
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest" });
  }, [summary]);

  if (error) return <p className="error small">{error}</p>;
  if (!summary) return <p className="muted small">Loading summary…</p>;
  return (
    <div className="eda small" ref={box}>
      <p>
        {formatValue(summary.row_count)} rows, {formatValue(summary.duplicate_rows)}{" "}
        duplicates
      </p>
      <dl>
        {summary.columns.map((column) => (
          <div key={column.name}>
            <dt>
              {column.name} <span className="muted">{column.type}</span>
            </dt>
            <dd>
              {column.missing > 0 && (
                <strong>
                  {formatValue(column.missing)} missing ({column.missing_percent}%).{" "}
                </strong>
              )}
              {describe(column)}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/** Put the most useful statistics of a column in one short line. */
function describe({ type, stats, unique }) {
  if (type === "number") {
    const [min, max, mean] = [stats.min, stats.max, stats.mean].map((n) => formatValue(n));
    return `${min} to ${max}, average ${mean}`;
  }
  if (type === "date") return `${stats.earliest} to ${stats.latest}`;
  if (type === "text") {
    return `${formatValue(unique)} different, most common: ${stats.most_common}`;
  }
  return "No values";
}
