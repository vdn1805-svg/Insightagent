import { formatValue, isNumberColumn, prettyName } from "../format.js";

/** Show the rows in a scrollable table, with numbers aligned to the right. */
export default function ResultTable({ rows, truncated }) {
  if (rows.length === 0) return null;
  const columns = Object.keys(rows[0]).map((name) => ({
    name,
    className: isNumberColumn(rows, name)
      ? "number"
      : name === "why_unusual"
        ? "reason"
        : undefined,
  }));
  return (
    <>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="Result table">
        <table>
          <thead>
            <tr>
              {columns.map(({ name, className }) => (
                <th key={name} className={className} scope="col">
                  {prettyName(name)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                {columns.map(({ name, className }) => (
                  <td key={name} className={className}>
                    {formatValue(row[name], name)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        {truncated
          ? `Showing the first ${rows.length} rows. There are more.`
          : `${rows.length} ${rows.length === 1 ? "row" : "rows"}`}
      </p>
    </>
  );
}
