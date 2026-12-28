import { useState } from "react";
import { findInsights } from "../insights.js";
import { prepareChart } from "../chartData.js";
import { ForecastChart, ModelComparison, Reasons } from "./ForecastResult.jsx";
import Icon from "./Icon.jsx";
import ResultChart from "./ResultChart.jsx";
import ResultTable from "./ResultTable.jsx";

const KINDS = {
  sql: { icon: "table", title: "Answer from your data" },
  forecast: { icon: "trend", title: "Forecast" },
  anomaly: { icon: "alert", title: "Unusual records" },
};

/** An answer: first the main point, then key facts, a chart, and the details. */
export default function Answer({ answer }) {
  const kind = KINDS[answer.path];
  const insights = findInsights(answer);
  return (
    <div className="answer">
      <p className="answer-kind">
        <Icon name={kind.icon} size={16} /> {kind.title}
      </p>
      <p className="summary">{answer.summary}</p>
      {insights.length > 0 && (
        <dl className="insights" aria-label="Key facts">
          {insights.map(({ label, value, note }) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd className="value">{value}</dd>
              {note && <dd className="muted small">{note}</dd>}
            </div>
          ))}
        </dl>
      )}
      <Views answer={answer} />
      {answer.forecast?.reasons.length > 0 && <Reasons reasons={answer.forecast.reasons} />}
      {answer.notes.length > 0 && (
        <section className="message">
          <h3>Good to know</h3>
          <ul>
            {answer.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </section>
      )}
      <div className="more">
        {answer.forecast && <ModelComparison scores={answer.forecast.scores} />}
        <HowItWorked answer={answer} />
      </div>
    </div>
  );
}

/** The same rows as a chart or as a table. */
function Views({ answer }) {
  const { rows, forecast, truncated, chart_type: chartType } = answer;
  const hasChart = Boolean(forecast ?? prepareChart(rows, chartType));
  const [view, setView] = useState(hasChart ? "chart" : "table");
  if (rows.length === 0) return <p className="muted">No rows match this question.</p>;
  return (
    <section>
      {hasChart && (
        <div className="tabs" role="group" aria-label="Show as">
          {["chart", "table"].map((name) => (
            <button key={name} aria-pressed={view === name} onClick={() => setView(name)}>
              {name === "chart" ? "Chart" : "Table"}
            </button>
          ))}
        </div>
      )}
      {view === "table" && <ResultTable rows={rows} truncated={truncated} />}
      {view === "chart" && forecast && <ForecastChart rows={rows} forecast={forecast} />}
      {view === "chart" && !forecast && <ResultChart rows={rows} chartType={chartType} />}
    </section>
  );
}

const LAST_STEP = {
  sql: "The AI wrote the short answer from these rows.",
  forecast:
    "The forecasting models were tested on your past data. The simple one is used unless another is clearly better.",
  anomaly: "A program compared all rows and picked those that differ most from the rest.",
};

/** The steps behind the answer, so that people can check it. */
function HowItWorked({ answer }) {
  const { tables_used: used, tables_read: read, table_count: total, attempts } = answer;
  return (
    <details>
      <summary>How this answer was made</summary>
      <ol className="steps">
        <li>
          Your question was matched with the data in <strong>{used.join(", ")}</strong>
          {read.length < total &&
            ` (chosen from ${total} tables, of which the AI read ${read.length})`}
          .
        </li>
        <li>
          The AI wrote a database query, which can read the data but never change it.
          {attempts > 1 && ` It needed ${attempts} tries.`}
          <pre>{answer.sql}</pre>
        </li>
        <li>{LAST_STEP[answer.path]}</li>
      </ol>
      <p className="muted small">
        AI can misunderstand a question. For important decisions, check the query. If the
        wrong table was used, write the name of the right one in your question.
      </p>
    </details>
  );
}
