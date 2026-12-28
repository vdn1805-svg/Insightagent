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

/** 351737.01 becomes "351,737". Small numbers keep one decimal. */
export function formatWhole(value) {
  const digits = Math.abs(value) < 100 ? 1 : 0;
  return value.toLocaleString("en-US", { maximumFractionDigits: digits });
}

/** 351737 becomes "351.7K", for the short labels on an axis. */
export const compact = (value) =>
  value.toLocaleString("en-US", { notation: "compact", maximumFractionDigits: 1 });

const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");

/** "2026-12" becomes "Dec 2026", and "2026-12-01" becomes "1 Dec 2026". */
export function formatPeriod(period) {
  const [year, month, day] = period.split("-").map(Number);
  return `${day ? `${day} ` : ""}${MONTHS[month - 1]} ${year}`;
}

/** True if every value in the column is a number (empty values are ignored). */
export function isNumberColumn(rows, column) {
  const values = rows.map((row) => row[column]).filter((value) => value !== null);
  return values.length > 0 && values.every((value) => typeof value === "number");
}

/** 1 becomes "1 row", and 1200 becomes "1,200 rows". */
export const count = (number, word) =>
  `${number.toLocaleString("en-US")} ${word}${number === 1 ? "" : "s"}`;

/** "Today", "Yesterday" or "27 Dec 2026", in the time zone of the user. */
export function formatDay(time) {
  const day = new Date(time);
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (day.toDateString() === new Date().toDateString()) return "Today";
  if (day.toDateString() === yesterday.toDateString()) return "Yesterday";
  return `${day.getDate()} ${MONTHS[day.getMonth()]} ${day.getFullYear()}`;
}

export { isId, isYear };
