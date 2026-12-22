import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { prepareChart } from "../chartData.js";
import { formatValue, prettyName } from "../format.js";

const TICK = { fill: "var(--text-secondary)", fontSize: 12 };
const MAX_LABEL = 26;
const shorten = (text) => (text.length > MAX_LABEL ? `${text.slice(0, MAX_LABEL - 1)}…` : text);
const compact = (value) =>
  value.toLocaleString("en-US", { notation: "compact", maximumFractionDigits: 1 });

/** Draw the rows as a bar, line or pie chart. Shows nothing if no chart fits. */
export default function ResultChart({ rows, chartType }) {
  const chart = prepareChart(rows, chartType);
  if (!chart) return null;

  const value = prettyName(chart.valueColumn);
  const label = chart.labelColumns.map(prettyName).join(" and ").toLowerCase();
  const Chart = { bar: Bars, line: Lines, pie: Slices }[chart.type];
  return (
    <figure className="chart">
      <figcaption>
        {value} by {label}
        {chart.points.length < chart.total && (
          <span className="muted">
            {" "}
            (first {chart.points.length} of {chart.total})
          </span>
        )}
      </figcaption>
      <Chart points={chart.points} name={value} />
    </figure>
  );
}

/** The box that appears when you point at a bar, a dot or a slice. */
function ChartTooltip({ active, payload, name }) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="tooltip">
      <strong>{formatValue(point.value)}</strong>
      <div>{point.label}</div>
      <div className="muted">{name}</div>
    </div>
  );
}

function Bars({ points, name }) {
  // Bars lie flat so that long names stay readable.
  const longest = Math.max(...points.map((point) => shorten(point.label).length));
  return (
    <ResponsiveContainer width="100%" height={points.length * 34 + 12}>
      <BarChart data={points} layout="vertical" margin={{ right: 72, left: 0 }}>
        <XAxis type="number" hide />
        <YAxis
          type="category"
          dataKey="label"
          width={longest * 7 + 16}
          interval={0}
          tick={TICK}
          tickFormatter={shorten}
          tickLine={false}
          axisLine={{ stroke: "var(--axis)" }}
        />
        <Tooltip
          content={<ChartTooltip name={name} />}
          cursor={{ fill: "var(--hover)" }}
          isAnimationActive={false}
        />
        <Bar
          dataKey="value"
          fill="var(--series-1)"
          maxBarSize={20}
          radius={[0, 4, 4, 0]}
          isAnimationActive={false}
        >
          <LabelList
            dataKey="value"
            position="right"
            formatter={(value) => formatValue(value)}
            fill="var(--text-primary)"
            fontSize={12}
          />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function Lines({ points, name }) {
  const dot = { r: 4, fill: "var(--series-1)", stroke: "var(--surface)", strokeWidth: 2 };
  return (
    <ResponsiveContainer width="100%" height={260}>
      <LineChart data={points} margin={{ top: 8, right: 24, left: 0, bottom: 4 }}>
        <CartesianGrid vertical={false} stroke="var(--grid)" />
        <XAxis
          dataKey="label"
          tick={TICK}
          tickLine={false}
          axisLine={{ stroke: "var(--axis)" }}
          minTickGap={16}
        />
        <YAxis
          tick={TICK}
          tickFormatter={compact}
          tickLine={false}
          axisLine={false}
          width={52}
        />
        <Tooltip
          content={<ChartTooltip name={name} />}
          cursor={{ stroke: "var(--axis)" }}
          isAnimationActive={false}
        />
        <Line
          type="linear"
          dataKey="value"
          stroke="var(--series-1)"
          strokeWidth={2}
          dot={points.length <= 31 ? dot : false}
          activeDot={{ ...dot, r: 5 }}
          isAnimationActive={false}
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

function Slices({ points, name }) {
  const total = points.reduce((sum, point) => sum + point.value, 0);
  const slices = points.map((point, index) => ({
    ...point,
    fill: `var(--series-${index + 1})`,
  }));
  return (
    <div className="pie">
      <ResponsiveContainer width={200} height={200}>
        <PieChart>
          <Pie
            data={slices}
            dataKey="value"
            nameKey="label"
            outerRadius={92}
            startAngle={90}
            endAngle={-270}
            stroke="var(--surface)"
            strokeWidth={2}
            isAnimationActive={false}
          />
          <Tooltip content={<ChartTooltip name={name} />} isAnimationActive={false} />
        </PieChart>
      </ResponsiveContainer>
      <ul className="legend">
        {slices.map((slice) => (
          <li key={slice.label}>
            <span className="swatch" style={{ background: slice.fill }} />
            <span>{slice.label}</span>
            <strong>{((100 * slice.value) / total).toFixed(1)}%</strong>
          </li>
        ))}
      </ul>
    </div>
  );
}
