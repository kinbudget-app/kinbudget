import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useAccounts, useGet } from "../api/client";
import type { Analytics, EnvelopeReport, MailStatus, StatementList, TransactionPage } from "../api/types";
import { Columns } from "../components/Columns";
import { MonthPicker } from "../components/MonthPicker";
import { Empty, negative, PageHeader, Panel, Problem, Warning } from "../components/ui";
import { euros, isoDay, monthName, monthRange } from "../format";

const TOP_CATEGORIES = 6;
const TOP_RECURRING = 5;

/** One month at a glance: spending, income, budget, balances and what is waiting for review. */
export function Dashboard() {
  const { t } = useTranslation();
  const statements = useGet<StatementList>("/statements").data?.items ?? [];
  // Statements arrive after the month ends, so start at the newest month that has one.
  const newest = statements.find((s) => s.status === "committed")?.period_start?.slice(0, 7);
  const [chosen, setChosen] = useState<string | null>(null);
  const month = chosen ?? newest ?? isoDay(new Date()).slice(0, 7);
  const { start, end } = monthRange(month);
  const totals = useGet<TransactionPage>(`/transactions?start=${start}&end=${end}&page_size=1`);
  const review = useGet<TransactionPage>("/transactions?status=unclassified&page_size=1").data?.total ?? 0;
  const mailStatus = useGet<MailStatus>("/mail").data;
  const mail = mailStatus?.enabled ? mailStatus : undefined;
  const accounts = useAccounts();
  const balance = (type: string) => {
    const known = accounts.filter((a) => a.type === type && a.balance_cents !== null);
    return known.length ? known.reduce((sum, a) => sum + (a.balance_cents ?? 0), 0) : null;
  };
  const drafts = statements.filter((s) => s.status === "draft").length;
  const spent = totals.data?.spending_cents ?? 0;
  const income = totals.data?.income_cents ?? 0;
  const bank = balance("bank");
  const owed = balance("credit");
  const analytics = useGet<Analytics>(`/analytics?month=${month}`).data;
  const budget = useGet<EnvelopeReport>(`/envelopes?month=${month}`).data;

  // Spending and income of the month before, for the change under each figure.
  const index = analytics?.months.findIndex((m) => m.month === month) ?? -1;
  const before = index > 0 ? analytics?.months[index - 1] : undefined;
  const saved = income > 0 ? Math.round(((income - spent) / income) * 100) : null;
  const top = analytics?.categories.filter((c) => c.cents > 0).slice(0, TOP_CATEGORIES) ?? [];
  const rest = (analytics?.categories ?? []).filter((c) => c.cents > 0).slice(TOP_CATEGORIES);
  const restCents = rest.reduce((sum, c) => sum + c.cents, 0);
  const largest = Math.max(1, ...top.map((c) => c.cents), restCents);
  const repeating = analytics?.recurring.reduce((sum, r) => sum + r.typical_cents, 0) ?? 0;

  return (
    <div className="space-y-6">
      <PageHeader title={t("nav.dashboard")}>
        <MonthPicker month={month} onChange={setChosen} max={analytics?.latest_month} />
      </PageHeader>
      <Problem error={totals.error} />
      <section className="card grid grid-cols-2 gap-x-4 gap-y-6 p-5 sm:p-6 lg:grid-cols-4">
        <Figure
          label={t("dashboard.spending")}
          value={euros(spent)}
          note={before && <Change now={spent} before={before.spending_cents} />}
          large
        />
        <Figure
          label={t("dashboard.income")}
          value={euros(income)}
          note={before && <Change now={income} before={before.income_cents} />}
          large
          tone="text-in"
        />
        <Figure label={t("dashboard.net")} value={euros(income - spent)} large tone={negative(income - spent)} />
        <Figure
          label={t("dashboard.saved")}
          value={saved === null ? "—" : `${saved}%`}
          note={t("dashboard.savedNote")}
          large
        />
      </section>

      {analytics && analytics.months.length > 0 && (
        <section className="grid gap-4 lg:grid-cols-5">
          <div className="card p-4 sm:p-5 lg:col-span-3">
            <h2 className="mb-3">{t("analytics.flow")}</h2>
            <Columns
              label={t("analytics.flow")}
              series={[
                { key: "income_cents", name: t("analytics.income"), color: "var(--series-income)" },
                { key: "spending_cents", name: t("analytics.spending"), color: "var(--series-spending)" },
              ]}
              rows={analytics.months.map((m) => ({ ...m }))}
            />
          </div>
          <div className="card p-4 sm:p-5 lg:col-span-2">
            <div className="mb-3 flex items-baseline justify-between gap-2">
              <h2>{t("dashboard.whereItWent")}</h2>
              <Link className="link text-sm" to="/analytics">
                {t("nav.analytics")}
              </Link>
            </div>
            {top.length === 0 && <Empty icon="chart" compact>{t("analytics.empty")}</Empty>}
            <ul className="space-y-2.5">
              {[...top, ...(restCents > 0 ? [{ id: -1, name: t("dashboard.other"), cents: restCents }] : [])].map((item) => (
                <li key={item.id ?? "none"}>
                  <span className="flex justify-between gap-3 text-sm">
                    <span className="truncate">{item.name ?? t("analytics.uncategorised")}</span>
                    <span className="num font-medium">{euros(item.cents)}</span>
                  </span>
                  <span className="mt-1 block h-2 rounded-r bg-tint" aria-hidden>
                    <span
                      className={`block h-full rounded-r ${item.id === -1 ? "bg-soft" : "bg-spending"}`}
                      style={{ width: `${(item.cents / largest) * 100}%` }}
                    />
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}

      <section className="grid gap-4 lg:grid-cols-3">
        {budget && budget.planned_cents > 0 ? (
          <Panel title={t("dashboard.budgetTitle", { month: monthName(month) })} main>
            <Meter
              label={t("dashboard.budgetUsed")}
              spent={-budget.activity_cents}
              planned={budget.planned_cents}
            />
            <dl className="mt-4 space-y-1.5 text-sm">
              <Row label={t("budget.toBeBudgeted")} cents={budget.to_assign_cents} />
              <Row label={t("budget.budgeted")} cents={budget.planned_cents} />
              <Row label={t("budget.activity")} cents={budget.activity_cents} />
            </dl>
            {budget.overspent_cents > 0 && (
              <p className="mt-3 flex items-start gap-2 rounded-lg bg-warn-tint p-2.5 text-sm text-warn">
                <Warning />
                <span>{t("dashboard.overspent", { amount: euros(budget.overspent_cents) })}</span>
              </p>
            )}
            <Link className="link mt-3 inline-block text-sm" to={`/budget?month=${month}`}>
              {t("dashboard.openBudget")}
            </Link>
          </Panel>
        ) : (
          <Panel title={t("nav.budget")} main>
            <p className="text-soft">{t("dashboard.noBudget")}</p>
            <Link className="link mt-3 inline-block text-sm" to={`/budget?month=${month}`}>
              {t("dashboard.openBudget")}
            </Link>
          </Panel>
        )}

        <Panel title={t("budget.nature")}>
          {budget && budget.non_discretionary.activity_cents + budget.discretionary.activity_cents < 0 ? (
            <Split
              parts={[
                { label: t("budget.nonDiscretionary"), cents: -budget.non_discretionary.activity_cents, tone: "bg-accent" },
                { label: t("budget.discretionary"), cents: -budget.discretionary.activity_cents, tone: "bg-soft" },
              ]}
            />
          ) : (
            <Empty icon="chart" compact>{t("analytics.empty")}</Empty>
          )}
          {budget && budget.uncategorised_cents !== 0 && (
            <p className="mt-3 text-sm text-soft">
              {t("dashboard.uncategorised", { amount: euros(Math.abs(budget.uncategorised_cents)) })}
            </p>
          )}
        </Panel>

        <Panel title={t("analytics.recurring")}>
          {analytics && analytics.recurring.length > 0 ? (
            <>
              <p className="num text-xl font-semibold">{euros(repeating)}</p>
              <p className="mb-2 text-sm text-soft">{t("dashboard.recurringNote", { count: analytics.recurring.length })}</p>
              <ul className="divide-y divide-line text-sm">
                {analytics.recurring.slice(0, TOP_RECURRING).map((r) => (
                  <li key={`${r.name}-${r.last_date}`} className="flex justify-between gap-3 py-1.5">
                    <span className="truncate">{r.name}</span>
                    <span className="num font-medium">{euros(r.typical_cents)}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="text-soft">{t("analytics.noRecurring")}</p>
          )}
        </Panel>
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        <div className="card p-5">
          <Figure
            label={t("dashboard.bank")}
            value={bank === null ? "—" : euros(bank)}
            note={t(bank === null ? "dashboard.noBank" : "dashboard.bankNote")}
          />
        </div>
        <div className="card p-5">
          <Figure label={t("dashboard.cash")} value={euros(balance("cash") ?? 0)} />
        </div>
        {owed !== null && (
          <div className="card p-5">
            <Figure label={t("dashboard.owed")} value={euros(Math.max(0, -owed))} note={t("dashboard.owedNote")} />
          </div>
        )}
      </section>
      <section className="card divide-y divide-line">
        {drafts > 0 && (
          <Task to="/documents" action={t("dashboard.draftsAction")}>
            {t("dashboard.drafts", { count: drafts })}
          </Task>
        )}
        {review > 0 && (
          <Task to="/transactions?status=unclassified" action={t("dashboard.reviewAction")}>
            {t("dashboard.review", { count: review })}
          </Task>
        )}
        {mail?.error && (
          <Task to="/documents" action={t("dashboard.mailAction")}>
            {t("dashboard.mailError")}
          </Task>
        )}
        {!drafts && !review && !mail?.error && <p className="p-5 text-soft">{t("dashboard.clear")}</p>}
      </section>
    </div>
  );
}

function Figure(props: { label: string; value: string; note?: ReactNode; large?: boolean; tone?: string }) {
  return (
    <div>
      <p className="text-xs font-semibold tracking-wide text-soft uppercase">{props.label}</p>
      <p className={`num mt-1 font-bold ${props.large ? "text-3xl tracking-tight" : "text-xl"} ${props.tone ?? ""}`}>{props.value}</p>
      {props.note && <p className="text-sm text-soft">{props.note}</p>}
    </div>
  );
}

function Task({ to, action, children }: { to: string; action: string; children: ReactNode }) {
  return (
    <p className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 py-4">
      <span>{children}</span>
      <Link className="link text-sm" to={to}>
        {action}
      </Link>
    </p>
  );
}

/** Worded as well as signed, so the direction does not depend on colour. */
function Change({ now, before }: { now: number; before: number }) {
  const { t } = useTranslation();
  const difference = now - before;
  if (difference === 0) return <>{t("analytics.same")}</>;
  return (
    <>
      {difference > 0 ? "▲ " : "▼ "}
      {t(difference > 0 ? "analytics.more" : "analytics.less", { amount: euros(Math.abs(difference)) })}
    </>
  );
}

function Row({ label, cents }: { label: string; cents: number }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-soft">{label}</dt>
      <dd className="num font-medium">{euros(cents)}</dd>
    </div>
  );
}

/** How much of the month's plan is used. Over the plan turns amber and says so in words. */
function Meter({ label, spent, planned }: { label: string; spent: number; planned: number }) {
  const { t } = useTranslation();
  const percent = Math.round((spent / planned) * 100);
  const over = spent > planned;
  return (
    <div>
      <p className="flex justify-between gap-3 text-sm">
        <span>{label}</span>
        <span className="num font-medium">{t("dashboard.of", { spent: euros(spent), planned: euros(planned) })}</span>
      </p>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.min(100, percent)}
        aria-valuetext={`${percent}%`}
        className="mt-1.5 h-3 overflow-hidden rounded-full bg-tint"
      >
        <div
          className={`h-full rounded-full ${over ? "bg-warn" : "bg-accent"}`}
          style={{ width: `${Math.min(100, Math.max(0, percent))}%` }}
        />
      </div>
      <p className={`mt-1 text-sm ${over ? "text-warn" : "text-soft"}`}>{percent}%</p>
    </div>
  );
}

/** One bar cut into labelled shares, with the figures written out beside it. */
function Split({ parts }: { parts: { label: string; cents: number; tone: string }[] }) {
  const total = parts.reduce((sum, p) => sum + p.cents, 0) || 1;
  return (
    <div>
      <div className="flex h-3 overflow-hidden rounded-full bg-tint" aria-hidden>
        {parts.map((p) => (
          <div key={p.label} className={p.tone} style={{ width: `${(p.cents / total) * 100}%` }} />
        ))}
      </div>
      <ul className="mt-3 space-y-1.5 text-sm">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center justify-between gap-3">
            <span className="flex items-center gap-2">
              <span className={`size-2.5 rounded-sm ${p.tone}`} aria-hidden /> {p.label}
            </span>
            <span className="num font-medium">
              {euros(p.cents)} · {Math.round((p.cents / total) * 100)}%
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
