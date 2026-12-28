import { useEffect, useRef, useState } from "react";
import { getEda } from "../api.js";
import { count, formatValue } from "../format.js";
import Icon from "./Icon.jsx";

/** The panel on the right: every table, what it contains, and its key facts. */
export default function DataPanel({ tables, openTable, onToggle, onClose }) {
  const uploaded = tables.filter((table) => table.uploaded);
  const sample = tables.filter((table) => !table.uploaded);
  return (
    <aside className="data-panel" id="data-panel" aria-label="Your data">
      <header>
        <h2>Your data</h2>
        <button className="icon-button" onClick={onClose} aria-label="Close the data panel">
          <Icon name="close" />
        </button>
      </header>
      <p className="muted small">
        These are the tables that InsightAgent can use. Open one to see what is inside.
      </p>
      <TableGroup
        title="Your files"
        about={
          uploaded.length > 0
            ? "Each CSV file you upload becomes one table."
            : "Nothing here yet. Upload a CSV file on the left to ask about your own data."
        }
        tables={uploaded}
        {...{ openTable, onToggle }}
      />
      <TableGroup
        title="Sample data"
        about="A made-up online music store, so that you can try the app right away."
        tables={sample}
        {...{ openTable, onToggle }}
      />
    </aside>
  );
}

function TableGroup({ title, about, tables, openTable, onToggle }) {
  return (
    <section>
      <h3>{title}</h3>
      <p className="muted small">{about}</p>
      <ul className="tables">
        {tables.map(({ name, description, row_count: rows }) => {
          const open = name === openTable;
          return (
            <li key={name} className={open ? "open" : undefined}>
              <button aria-expanded={open} onClick={() => onToggle(open ? null : name)}>
                <Icon name="chevron" size={16} />
                <span>
                  <strong>{name}</strong>
                  <span className="muted"> {count(rows, "row")}</span>
                  <span className="muted small">{description}</span>
                </span>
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

  // The table can be far down in the list, so scroll to its summary.
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest" });
  }, [summary]);

  if (error) return <p className="error small eda">{error}</p>;
  if (!summary) return <p className="muted small eda">Loading the summary…</p>;
  const missing = summary.columns.reduce((sum, column) => sum + column.missing, 0);
  return (
    <div className="eda small" ref={box}>
      <p>
        {count(summary.columns.length, "column")} ·{" "}
        {missing > 0 ? count(missing, "empty value") : "no empty values"} ·{" "}
        {summary.duplicate_rows > 0
          ? count(summary.duplicate_rows, "repeated row")
          : "no repeated rows"}
      </p>
      <dl>
        {summary.columns.map((column) => (
          <div key={column.name}>
            <dt>
              {column.name} <span className="chip">{column.type}</span>
            </dt>
            <dd className="muted">
              {describe(column)}
              {column.missing > 0 && (
                <strong> {column.missing_percent}% of the values are empty.</strong>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/** Put the most useful statistics of a column in one short sentence. */
function describe({ type, stats, unique }) {
  if (type === "number") {
    const [min, max, mean] = [stats.min, stats.max, stats.mean].map((n) => formatValue(n));
    return `From ${min} to ${max}, on average ${mean}.`;
  }
  if (type === "date") return `From ${stats.earliest} to ${stats.latest}.`;
  if (type === "text") {
    return `${count(unique, "different value")}. Most common: ${stats.most_common}.`;
  }
  return "This column is empty.";
}
