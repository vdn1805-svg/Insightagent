// Finds the key facts of an answer, which are shown as tiles above the chart.
// They are calculated here from the rows. The LLM does not write them.

import { prepareChart } from "./chartData.js";
import {
  formatPeriod,
  formatValue,
  formatWhole,
  isId,
  isNumberColumn,
  isYear,
  prettyName,
} from "./format.js";

const MAX_TILES = 3;

/** Return up to 3 facts: [{ label, value, note }]. */
export function findInsights(answer) {
  if (answer.rows.length === 0) return [];
  if (answer.forecast) return forecastFacts(answer);
  if (answer.path === "anomaly") return anomalyFacts(answer);
  if (answer.rows.length === 1) return singleFacts(answer.rows);
  return comparisonFacts(answer);
}

/** One row: show its numbers in large letters. */
function singleFacts(rows) {
  return Object.keys(rows[0])
    .filter((name) => isNumberColumn(rows, name) && !isId(name) && !isYear(name))
    .slice(0, MAX_TILES)
    .map((name) => ({ label: prettyName(name), value: formatValue(rows[0][name]) }));
}

function comparisonFacts({ rows, chart_type: chartType, truncated }) {
  const chart = prepareChart(rows, chartType);
  // With only a part of the rows, the highest one could be missing.
  if (!chart || truncated) return [];
  const sorted = [...chart.all].sort((a, b) => b.value - a.value);
  const [highest, lowest] = [sorted[0], sorted.at(-1)];
  if (highest.value === lowest.value) return [];

  const facts = [
    { label: "Highest", value: formatValue(highest.value), note: highest.label },
    // "Top 5" questions leave out smaller values, so do not call it the lowest of all.
    { label: "Lowest shown", value: formatValue(lowest.value), note: lowest.label },
  ];
  if (chart.type === "line") {
    const [first, last] = [chart.all[0], chart.all.at(-1)];
    if (first.value > 0) {
      const percent = (100 * (last.value - first.value)) / first.value;
      facts.push({
        label: "Change",
        value: `${percent > 0 ? "+" : ""}${percent.toFixed(1)}%`,
        note: `${first.label} to ${last.label}`,
      });
    }
  }
  return facts;
}

function forecastFacts({ rows, forecast }) {
  const { frequency, scores } = forecast;
  const total = rows.reduce((sum, row) => sum + row.predicted, 0);
  const [first, last] = [rows[0], rows.at(-1)].map((row) => formatPeriod(row[frequency]));
  const facts = [
    {
      label: `Expected ${prettyName(forecast.measure).toLowerCase()}`,
      value: formatWhole(total),
      note: rows.length === 1 ? first : `${first} to ${last}`,
    },
  ];
  if (rows.length === 1) {
    const { likely_low: low, likely_high: high } = rows[0];
    facts.push({
      label: "Likely range",
      value: `${formatWhole(low)} – ${formatWhole(high)}`,
      note: "The real value can still be outside",
    });
  } else {
    facts.push({
      label: `Average per ${frequency}`,
      value: formatWhole(total / rows.length),
      note: `${rows.length} ${frequency}s`,
    });
  }
  const chosen = scores.find((score) => score.chosen);
  if (chosen) {
    facts.push({
      label: "Typical error",
      value: `${chosen.error_percent.toFixed(1)}%`,
      note: "In tests on your past data",
    });
  }
  return facts;
}

function anomalyFacts({ rows, truncated }) {
  return [
    {
      label: "Rows to check",
      value: `${rows.length}${truncated ? "+" : ""}`,
      note: "Unusual does not always mean wrong",
    },
  ];
}
