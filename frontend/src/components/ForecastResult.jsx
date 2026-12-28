import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { prepareForecast } from "../chartData.js";
import { compact, formatPeriod, formatWhole, prettyName } from "../format.js";

const TICK = { fill: "var(--text-secondary)", fontSize: 12 };

const ABOUT_MODELS = {
  Baseline: "a simple average of past values",
  XGBoost: "many small decision trees",
  Prophet: "a trend plus repeating seasons",
};

/** The past and the forecast in one chart. */
export function ForecastChart({ rows, forecast }) {
  const { frequency } = forecast;
  const points = prepareForecast(rows, forecast);
  const line = { type: "linear", strokeWidth: 2, isAnimationActive: false };
  const dot = { r: 4, fill: "var(--series-2)", stroke: "var(--surface)", strokeWidth: 2 };
  return (
    <figure className="chart">
      <figcaption>
        {prettyName(forecast.measure)} per {frequency}
      </figcaption>
      <ul className="legend chart-legend">
        <li>
          <span className="line-key" style={{ borderColor: "var(--series-1)" }} />
          Actual
        </li>
        <li>
          <span className="line-key dashed" style={{ borderColor: "var(--series-2)" }} />
          Forecast
        </li>
        <li>
          <span className="swatch range" />
          Likely range
        </li>
      </ul>
      <ResponsiveContainer width="100%" height={280}>
        <ComposedChart data={points} margin={{ top: 8, right: 24, left: 0, bottom: 4 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis
            dataKey="period"
            tick={TICK}
            tickFormatter={(period) => formatPeriod(period)}
            tickLine={false}
            axisLine={{ stroke: "var(--axis)" }}
            minTickGap={24}
          />
          <YAxis
            tick={TICK}
            tickFormatter={compact}
            tickLine={false}
            axisLine={false}
            width={52}
          />
          <Tooltip
            content={<ForecastTooltip frequency={frequency} />}
            cursor={{ stroke: "var(--axis)" }}
            isAnimationActive={false}
          />
          <Area
            dataKey="range"
            type="linear"
            stroke="none"
            fill="var(--series-2)"
            fillOpacity={0.2}
            activeDot={false}
            isAnimationActive={false}
          />
          <Line {...line} dataKey="actual" stroke="var(--series-1)" dot={false} />
          <Line
            {...line}
            dataKey="predicted"
            stroke="var(--series-2)"
            strokeDasharray="5 4"
            // The first point only joins the two lines, so it gets no dot.
            dot={({ key, cx, cy, payload }) =>
              payload.isForecast && rows.length <= 31 ? (
                <circle key={key} cx={cx} cy={cy} {...dot} />
              ) : (
                <g key={key} />
              )
            }
          />
        </ComposedChart>
      </ResponsiveContainer>
    </figure>
  );
}

function ForecastTooltip({ active, payload, frequency }) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  const start = frequency === "week" ? "Week of " : "";
  return (
    <div className="tooltip">
      <strong>{formatWhole(point.isForecast ? point.predicted : point.actual)}</strong>
      <div>
        {start}
        {formatPeriod(point.period)}
      </div>
      <div className="muted">
        {point.isForecast
          ? `Forecast, likely ${formatWhole(point.range[0])} to ${formatWhole(point.range[1])}`
          : "Actual"}
      </div>
    </div>
  );
}

/** How well each model did, for people who want to know more. */
export function ModelComparison({ scores }) {
  return (
    <details>
      <summary>How the forecasting models compared</summary>
      <p className="muted small">
        Each model had to predict past periods it had not seen. The error says how far it
        was off, so lower is better. The simple Baseline is used unless another model is
        clearly better, because a tiny difference can be luck.
      </p>
      <table className="scores">
        <thead>
          <tr>
            <th scope="col">Model</th>
            <th scope="col" className="number">
              Average error
            </th>
            <th scope="col" className="number">
              Error %
            </th>
          </tr>
        </thead>
        <tbody>
          {scores.map((score) => (
            <tr key={score.model} className={score.chosen ? "chosen" : undefined}>
              <td>
                {score.model}
                {score.chosen && " ✓ used"}
                <span className="muted small"> {ABOUT_MODELS[score.model]}</span>
              </td>
              <td className="number">{formatWhole(score.mae)}</td>
              <td className="number">{score.error_percent.toFixed(1)}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** The main reasons that XGBoost found. */
export function Reasons({ reasons }) {
  return (
    <section>
      <h3>What influenced this forecast</h3>
      <ul className="reasons">
        {reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
      <p className="muted small">
        These explain what the model learned, not what causes the numbers.
      </p>
    </section>
  );
}
