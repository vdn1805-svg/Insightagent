// Decides which columns of a result go on the chart.

import { formatValue, isId, isNumberColumn, isYear } from "./format.js";

export const MAX_BARS = 15;
const MAX_SLICES = 6;

/**
 * Return { type, valueColumn, labelColumns, points, total }, or null if the
 * rows cannot be drawn honestly. The table is always shown as well.
 */
export function prepareChart(rows, chartType) {
  if (chartType === "table" || rows.length < 2) return null;

  const columns = Object.keys(rows[0]);
  const numbers = columns.filter((column) => isNumberColumn(rows, column));
  const texts = columns.filter((column) =>
    rows.some((row) => typeof row[column] === "string"),
  );

  // The calculated value is normally the last number, as in "name, total".
  const values = numbers.filter((column) => !isId(column) && !isYear(column));
  const valueColumn = values.at(-1);
  // Two text columns are joined, so first and last names appear together.
  const labelColumns = texts.length > 0 ? texts.slice(0, 2) : [columns[0]];
  if (!valueColumn || labelColumns.includes(valueColumn)) return null;

  const points = rows
    .filter((row) => row[valueColumn] !== null)
    .map((row) => ({
      label: labelColumns.map((name) => formatValue(row[name], name)).join(" "),
      value: row[valueColumn],
    }));
  if (points.length < 2) return null;

  let type = chartType;
  if (type === "line") {
    // Repeated dates mean several lines in one, which would draw a zigzag.
    const labels = new Set(points.map((point) => point.label));
    if (labelColumns.length > 1 || labels.size < points.length) return null;
  }
  const hasNegative = points.some((point) => point.value < 0);
  const sum = points.reduce((total, point) => total + point.value, 0);
  if (type === "pie" && (points.length > MAX_SLICES || hasNegative || sum === 0)) {
    type = "bar";
  }
  return {
    type,
    valueColumn,
    labelColumns,
    points: type === "bar" ? points.slice(0, MAX_BARS) : points,
    total: points.length,
  };
}

/** Join the past and the forecast into one list of points for the chart. */
export function prepareForecast(rows, { frequency, history }) {
  const past = history.map(({ period, value }) => ({ period, actual: value }));
  const last = past.at(-1);
  // Start the forecast at the last real value, so the lines touch.
  last.predicted = last.actual;
  last.range = [last.actual, last.actual];
  const future = rows.map((row) => ({
    period: row[frequency],
    predicted: row.predicted,
    range: [row.likely_low, row.likely_high],
    isForecast: true,
  }));
  return [...past, ...future];
}
