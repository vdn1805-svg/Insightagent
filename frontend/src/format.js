// Helpers that make names and values easy to read.

const isId = (column) => /(^|_)id$|[a-z]Id$|^ID$/.test(column);
const isYear = (column) => /year/i.test(column);

/** "total_spent" and "TotalSpent" both become "Total spent". */
export function prettyName(column) {
  const words = column
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replaceAll("_", " ")
    .trim()
    .toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** 1234.567 becomes "1,234.57", but ids and years stay as they are. */
export function formatValue(value, column = "") {
  if (value === null || value === undefined) return "–";
  if (typeof value !== "number") return String(value);
  if (isId(column) || isYear(column)) return String(value);
  return value.toLocaleString("en-US", { maximumFractionDigits: 2 });
}

/** True if every value in the column is a number (empty values are ignored). */
export function isNumberColumn(rows, column) {
  const values = rows.map((row) => row[column]).filter((value) => value !== null);
  return values.length > 0 && values.every((value) => typeof value === "number");
}

export { isId, isYear };
