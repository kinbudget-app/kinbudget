import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axisEuros, euros, monthName, shortMonth } from "../format";

export interface Series {
  key: string;
  name: string;
  color: string;
}

type Row = { month: string } & Record<string, string | number>;

interface Props {
  rows: Row[];
  series: Series[];
  label: string;
  /** How values, the axis, the x ticks and the tooltip heading are written. Euros by month if not given. */
  format?: (value: number) => string;
  axis?: (value: number) => string;
  tick?: (key: string) => string;
  heading?: (key: string) => string;
}

/** Monthly columns from a zero baseline, with a legend when there is more than one series. */
export function Columns({ rows, series, label, format = euros, axis = axisEuros, tick = shortMonth, heading = monthName }: Props) {
  // Wide enough for the longest label, which depends on the currency: "€2,000" or "CHF 2'000".
  const values = rows.flatMap((row) => series.map((s) => Number(row[s.key]) || 0));
  const longest = Math.max(...[0, ...values].map((v) => axis(v * 1.25).length));
  const axisWidth = Math.max(44, Math.ceil(longest * 7.2) + 10);
  return (
    <figure aria-label={label}>
      {series.length > 1 && (
        <ul className="mb-2 flex gap-4 text-sm text-soft">
          {series.map((s) => (
            <li key={s.key} className="flex items-center gap-1.5">
              <span className="size-2.5 rounded-sm" style={{ background: s.color }} /> {s.name}
            </li>
          ))}
        </ul>
      )}
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={rows} barGap={2} margin={{ top: 8, right: 0, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis dataKey="month" tickFormatter={tick} tickLine={false} stroke="var(--line)" tick={{ fill: "var(--soft)", fontSize: 12 }} />
          <YAxis tickFormatter={axis} width={axisWidth} tickLine={false} axisLine={false} tick={{ fill: "var(--soft)", fontSize: 12 }} />
          <Tooltip
            cursor={{ fill: "var(--tint)", opacity: 0.6 }}
            content={({ active, payload, label: month }) =>
              active && payload?.length ? (
                <div className="card px-3 py-2 text-sm shadow-lg">
                  <p className="text-soft">{heading(String(month))}</p>
                  {series.map((s) => (
                    <p key={s.key} className="flex items-center gap-2">
                      <span className="h-0.5 w-3" style={{ background: s.color }} />
                      <strong className="num">{format(Number(payload[0]?.payload[s.key] ?? 0))}</strong>
                      <span className="text-soft">{s.name}</span>
                    </p>
                  ))}
                </div>
              ) : null
            }
          />
          {series.map((s) => (
            <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} maxBarSize={24} radius={[4, 4, 0, 0]} isAnimationActive={false} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </figure>
  );
}
