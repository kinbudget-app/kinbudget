import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useCategories, useGet } from "../api/client";
import type { Analytics as Report, CategorySpend } from "../api/types";
import { Columns } from "../components/Columns";
import { MonthPicker } from "../components/MonthPicker";
import { SubscriptionsSection } from "../components/Subscriptions";
import { Empty, PageHeader, Problem, Tag } from "../components/ui";
import { axisEuros, euros, monthName, monthRange, shortDate } from "../format";

/** Matches SURPRISE_MIN_CENTS in the API's analytics service. */
const SURPRISE_MIN_CENTS = 5_000;

/** Income and spending over the last year, spending by category, and payments that repeat. */
export default function Analytics() {
  const { t } = useTranslation();
  const [chosen, setChosen] = useState<string | null>(null);
  const [picked, setPicked] = useState<number | null | undefined>(undefined);
  const report = useGet<Report>(chosen ? `/analytics?month=${chosen}` : "/analytics");
  const categories = useCategories();
  const data = report.data;

  const nameOf = (item: CategorySpend) => item.name ?? t("analytics.uncategorised");
  const shown = data?.categories.filter((c) => c.cents !== 0 || c.previous_cents) ?? [];
  const largest = Math.max(1, ...shown.map((c) => c.cents));
  const trend = data?.categories.find((c) => c.id === picked) ?? shown[0];
  const repeating = data?.recurring.reduce((sum, r) => sum + r.typical_cents, 0) ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader title={t("nav.analytics")}>{data && <MonthPicker month={chosen ?? data.month} onChange={setChosen} max={data.latest_month} />}</PageHeader>
      <Problem error={report.error} />
      {report.isPending && <p className="text-soft">{t("common.loading")}</p>}
      {data && (
        <>
          <section className="card p-4 sm:p-5">
            <h2 className="mb-3">{t("analytics.flow")}</h2>
            <Columns
              label={t("analytics.flow")}
              series={[
                { key: "income_cents", name: t("analytics.income"), color: "var(--series-income)" },
                { key: "spending_cents", name: t("analytics.spending"), color: "var(--series-spending)" },
              ]}
              rows={data.months.map((m) => ({ ...m }))}
            />
            <details className="mt-2 text-sm">
              <summary className="min-h-9 py-2 text-soft">{t("analytics.table")}</summary>
              <table className="w-full">
                <thead className="text-soft">
                  <tr>
                    <th className="py-1 text-left font-medium">{t("analytics.month")}</th>
                    <th className="text-right font-medium">{t("analytics.income")}</th>
                    <th className="text-right font-medium">{t("analytics.spending")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {data.months.map((m) => (
                    <tr key={m.month}>
                      <td className="py-1.5">{monthName(m.month)}</td>
                      <td className="num text-right">{euros(m.income_cents)}</td>
                      <td className="num text-right">{euros(m.spending_cents)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </section>

          <section className="card p-4 sm:p-5">
            <h2>{t("analytics.byCategory")}</h2>
            <p className="mb-3 text-sm text-soft">
              {data.previous ? t("analytics.against", { month: monthName(data.previous) }) : t("analytics.noPrevious")}
            </p>
            {shown.length === 0 && <Empty icon="chart" compact>{t("analytics.empty")}</Empty>}
            <ul>
              {shown.map((item) => (
                <li key={item.id ?? "none"}>
                  <button
                    className={`w-full rounded-lg px-2 py-2 text-left hover:bg-page ${trend?.id === item.id ? "bg-page" : ""}`}
                    aria-pressed={trend?.id === item.id}
                    onClick={() => setPicked(item.id)}
                  >
                    <span className="flex justify-between gap-3 text-sm">
                      <span className="truncate font-medium">{nameOf(item)}</span>
                      <span className="num font-medium">{euros(item.cents)}</span>
                    </span>
                    <span className="mt-1 block h-2" aria-hidden>
                      <span className="block h-full rounded-r bg-spending" style={{ width: `${(Math.max(0, item.cents) / largest) * 100}%` }} />
                    </span>
                    {item.previous_cents !== null && <Change now={item.cents} before={item.previous_cents} />}
                  </button>
                </li>
              ))}
            </ul>
          </section>

          <section className="card p-4 sm:p-5">
            <h2>{t("analytics.surprises")}</h2>
            <p className="mb-2 text-sm text-soft">{t("analytics.surprisesNote", { amount: axisEuros(SURPRISE_MIN_CENTS) })}</p>
            {data.surprises.length === 0 && <p>{t("analytics.noSurprises")}</p>}
            <ul className="divide-y divide-line">
              {data.surprises.map((item) => (
                <li key={item.id} className="flex justify-between gap-4 py-2.5">
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{item.name}</span>
                    <span className="block text-sm text-soft">
                      {[
                        shortDate(item.date),
                        categories.find((c) => c.id === item.category_id)?.name ?? t("analytics.uncategorised"),
                        item.typical_cents === null ? t("analytics.firstTime") : t("analytics.usually", { amount: euros(item.typical_cents) }),
                      ].join(" · ")}
                    </span>
                  </span>
                  <span className="num shrink-0 font-medium">{euros(item.cents)}</span>
                </li>
              ))}
            </ul>
          </section>

          {trend && (
            <section className="card p-4 sm:p-5">
              <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
                <h2>{t("analytics.trend", { name: nameOf(trend) })}</h2>
                <Link
                  className="link text-sm"
                  to={`/transactions?month=${data.month}&category=${trend.id ?? "none"}`}
                  aria-label={`${t("nav.transactions")}: ${nameOf(trend)}, ${shortDate(monthRange(data.month).start)}`}
                >
                  {t("nav.transactions")}
                </Link>
              </div>
              <Columns
                label={t("analytics.trend", { name: nameOf(trend) })}
                series={[{ key: "cents", name: nameOf(trend), color: "var(--series-spending)" }]}
                rows={data.months.map((m, i) => ({ month: m.month, cents: trend.trend_cents[i] ?? 0 }))}
              />
              <p className="text-sm text-soft">{t("analytics.pick")}</p>
            </section>
          )}

          <section className="card p-4 sm:p-5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2>{t("analytics.recurring")}</h2>
              {repeating > 0 && (
                <p className="num font-medium">
                  {t("analytics.total", { amount: euros(repeating) })} <span className="font-normal text-soft">· {t("analytics.perYear", { amount: euros(repeating * 12) })}</span>
                </p>
              )}
            </div>
            <p className="mb-2 text-sm text-soft">{t("analytics.recurringNote")}</p>
            {data.recurring.length === 0 && <p>{t("analytics.noRecurring")}</p>}
            <ul className="divide-y divide-line">
              {data.recurring.map((item) => (
                <li key={`${item.name}-${item.last_date}-${item.typical_cents}`} className="flex justify-between gap-4 py-2.5">
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{item.name}</span>
                    <span className="block text-sm text-soft">
                      {[
                        categories.find((c) => c.id === item.category_id)?.name,
                        item.change === "new" ? t("analytics.since", { month: monthName(item.first_month) }) : t("analytics.seen", { count: item.months_seen }),
                        t("analytics.last", { date: shortDate(item.last_date) }),
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                    <span className="mt-1 flex flex-wrap gap-1.5 empty:hidden">
                      {item.change === "new" && <Tag tone="warn">{t("analytics.new")}</Tag>}
                      {item.change === "up" && item.previous_cents && (
                        <Tag tone="warn">{t("analytics.up", { share: Math.round(((item.latest_cents - item.previous_cents) / item.previous_cents) * 100) })}</Tag>
                      )}
                      {item.marked && <Tag tone="info">{t("tx.recurring")}</Tag>}
                    </span>
                  </span>
                  <span className="shrink-0 text-right">
                    <span className="num block font-medium">{euros(item.change === "up" ? item.latest_cents : item.typical_cents)}</span>
                    {item.change === "up" && item.previous_cents && (
                      <span className="num block text-xs text-soft">{t("analytics.upFrom", { amount: euros(item.previous_cents) })}</span>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          </section>

          <SubscriptionsSection month={data.month} />
        </>
      )}
    </div>
  );
}

/** Worded as well as signed, so the direction does not depend on colour. */
function Change({ now, before }: { now: number; before: number }) {
  const { t } = useTranslation();
  const difference = now - before;
  if (difference === 0) return <span className="mt-1 block text-xs text-soft">{t("analytics.same")}</span>;
  return (
    <span className="mt-1 block text-xs text-soft">
      {difference > 0 ? "▲ " : "▼ "}
      {t(difference > 0 ? "analytics.more" : "analytics.less", { amount: euros(Math.abs(difference)) })}
    </span>
  );
}
