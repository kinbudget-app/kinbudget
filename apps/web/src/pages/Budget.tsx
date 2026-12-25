import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { api, useGet, useSave } from "../api/client";
import type { EnvelopeGroup, EnvelopeReport, EnvelopeRow, TransactionPage } from "../api/types";
import { MonthPicker } from "../components/MonthPicker";
import { Renewals } from "../components/Subscriptions";
import { Amount, Check, negative, Notice, PageHeader, Panel, Problem, Warning } from "../components/ui";
import { centsToInput, dayMonth, euros, monthName, monthRange, parseEuros } from "../format";

/** Envelope budgeting: plan money per category each month. What is not spent carries over. */
export function Budget() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const chosen = params.get("month") ?? "";
  const report = useGet<EnvelopeReport>(`/envelopes${chosen ? `?month=${chosen}` : ""}`);
  const data = report.data;
  const month = chosen || data?.month || "";
  const [selected, setSelected] = useState<number | null>(null);
  const [closed, setClosed] = useState<Set<number>>(new Set());
  const [hideEmpty, setHideEmpty] = useState(false);
  const copy = useSave(() => api<{ count: number }>(`/envelopes/${month}/copy-previous`, "POST"));
  const fill = useSave(() => api<{ count: number }>(`/envelopes/${month}/fill-from-history`, "POST"));

  const rows = data?.groups.flatMap((group) => group.rows) ?? [];
  const current = rows.find((row) => row.category_id === selected);
  const isEmpty = (row: EnvelopeRow) =>
    row.category_id !== selected && !row.planned_cents && !row.carried_cents && !row.activity_cents && !row.available_cents;
  // Hiding is only a view: totals still count every envelope.
  const groups = hideEmpty
    ? (data?.groups ?? []).flatMap((group) => {
        const rows = group.rows.filter((row) => !isEmpty(row));
        return rows.length ? [{ ...group, rows }] : [];
      })
    : (data?.groups ?? []);
  const nothingPlanned = data !== undefined && rows.every((row) => row.planned_cents === 0 && row.carried_cents === 0);
  const toggle = (id: number) =>
    setClosed((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="space-y-5">
      <PageHeader title={t("nav.budget")}>
        {month && (
          <MonthPicker
            month={month}
            onChange={(value) => {
              setSelected(null);
              copy.reset();
              fill.reset();
              setParams({ month: value }, { replace: true });
            }}
          />
        )}
        <button
          className="btn"
          disabled={!month || copy.isPending}
          onClick={() => {
            fill.reset();
            copy.mutate(undefined);
          }}
        >
          {t("budget.copy")}
        </button>
        <button
          className="btn"
          disabled={!month || fill.isPending}
          onClick={() => {
            copy.reset();
            fill.mutate(undefined);
          }}
        >
          {t("budget.fill")}
        </button>
      </PageHeader>
      <Problem error={report.error ?? copy.error ?? fill.error} />
      {copy.data && <Notice>{copy.data.count ? t("budget.copied", { count: copy.data.count }) : t("budget.copiedNone")}</Notice>}
      {fill.data && <Notice>{fill.data.count ? t("budget.filled", { count: fill.data.count }) : t("budget.filledNone")}</Notice>}
      {report.isPending && <p className="text-soft">{t("common.loading")}</p>}

      {data && (
        <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <div className="min-w-0 space-y-4">
            {nothingPlanned && <Notice>{t("budget.start")}</Notice>}
            <Check label={t("budget.hideEmpty")} checked={hideEmpty} onChange={setHideEmpty} />
            <div className="card overflow-hidden">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs tracking-wide text-soft uppercase">
                    <th scope="col" className="px-4 py-2.5 font-medium">
                      {t("budget.envelope")}
                    </th>
                    <th scope="col" className="w-28 px-2 py-2.5 text-right font-medium">
                      {t("budget.budgeted")}
                    </th>
                    <th scope="col" className="hidden w-28 px-2 py-2.5 text-right font-medium sm:table-cell">
                      {t("budget.activity")}
                    </th>
                    <th scope="col" className="w-28 py-2.5 pr-4 pl-2 text-right font-medium">
                      {t("budget.available")}
                    </th>
                  </tr>
                </thead>
                {groups.map((group) => (
                  <Group
                    key={group.id}
                    group={group}
                    month={data.month}
                    open={!closed.has(group.id)}
                    selected={selected}
                    onToggle={() => toggle(group.id)}
                    onSelect={setSelected}
                  />
                ))}
              </table>
              {groups.length === 0 && <p className="p-6 text-center text-soft">{t("budget.allEmpty")}</p>}
            </div>
          </div>

          <aside className="contents lg:sticky lg:top-6 lg:block lg:max-h-[calc(100dvh-3rem)] lg:space-y-4 lg:overflow-y-auto">
            <div className="order-first lg:order-none">
            <Panel title={t("budget.toBeBudgeted")} main>
              <p className={`num text-3xl font-semibold tracking-tight ${negative(data.to_assign_cents)}`}>
                {data.to_assign_cents < 0 && <Warning />} {euros(data.to_assign_cents)}
              </p>
              <p className="mt-1 text-sm text-soft">{t("budget.toBeBudgetedNote")}</p>
              <Line label={t("budget.budgetedThisMonth")} cents={data.planned_cents} />
              {data.typical_income_cents > 0 && <Line label={t("budget.typicalIncome")} cents={data.typical_income_cents} />}
              {data.to_assign_cents < 0 && (
                <div className="mt-3">
                  <Notice tone="warn">{t("budget.overAssigned", { amount: euros(-data.to_assign_cents) })}</Notice>
                </div>
              )}
              {data.overspent_cents > 0 && (
                <div className="mt-3">
                  <Notice tone="warn">{t("budget.overspentNote", { amount: euros(data.overspent_cents) })}</Notice>
                </div>
              )}
            </Panel>
            </div>

            <div className="order-first lg:order-none">
              <Summary data={data} />
            </div>

            <Split data={data} />

            <Renewals month={data.month} />

            {current ? (
              <Activity row={current} month={data.month} />
            ) : (
              <p className="px-1 text-sm text-soft">{t("budget.pick")}</p>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

function Line({ label, cents }: { label: string; cents: number }) {
  return (
    <p className="mt-3 flex justify-between gap-3 border-t border-line pt-3 text-sm">
      <span>{label}</span>
      <span className="num font-medium">{euros(cents)}</span>
    </p>
  );
}

/** Income, spending and what is left, with the spending that has no envelope called out. */
function Summary({ data }: { data: EnvelopeReport }) {
  const { t } = useTranslation();
  const spent = -(data.activity_cents + data.uncategorised_cents);
  const left = data.income_cents - spent;
  return (
    <Panel title={t("budget.summary", { month: monthName(data.month) })}>
      <div className="flex items-start justify-around gap-1 text-center">
        <Figure label={t("budget.income")} cents={data.income_cents} />
        <span className="pt-0.5 text-lg text-soft" aria-hidden>
          −
        </span>
        <Figure label={t("budget.spent")} cents={spent} />
        <span className="pt-0.5 text-lg text-soft" aria-hidden>
          =
        </span>
        <Figure label={t("budget.left")} cents={left} />
      </div>
      {data.uncategorised_cents !== 0 && (
        <p className="mt-3 border-t border-line pt-3 text-sm text-soft">
          {t("budget.noEnvelope", { amount: euros(-data.uncategorised_cents) })}{" "}
          <Link className="link" to={`/transactions?month=${data.month}&category=none`}>
            {t("budget.noEnvelopeAction")}
          </Link>
        </p>
      )}
    </Panel>
  );
}

const AIMS = { needs: 50, wants: 30, saved: 20 } as const;
type Part = keyof typeof AIMS;

/**
 * The 50/30/20 guide: needs, wants and savings as shares of income, for the plan and for what
 * was spent. Without income this month it uses a typical month's, so it works for uneven pay.
 */
function Split({ data }: { data: EnvelopeReport }) {
  const { t } = useTranslation();
  const basis = data.income_cents > 0 ? data.income_cents : data.typical_income_cents;
  const spent = -(data.activity_cents + data.uncategorised_cents);
  const parts: Record<Part, { planned: number; spent: number }> = {
    needs: { planned: data.non_discretionary.planned_cents, spent: -data.non_discretionary.activity_cents },
    wants: { planned: data.discretionary.planned_cents, spent: -data.discretionary.activity_cents },
    saved: { planned: basis - data.planned_cents, spent: basis - spent },
  };
  const share = (cents: number) => Math.round((cents / basis) * 100);
  return (
    <Panel title={t("budget.split")}>
      {basis <= 0 ? (
        <p className="text-sm text-soft">{t("budget.basisNone")}</p>
      ) : (
        <ul className="space-y-4">
          {(Object.keys(AIMS) as Part[]).map((part) => {
            const aim = AIMS[part];
            const actual = share(parts[part].spent);
            // Saving less than the aim is the warning sign; for needs and wants it is spending more.
            const off = part === "saved" ? actual < aim : actual > aim;
            return (
              <li key={part}>
                <p className="flex items-baseline justify-between gap-2 text-sm">
                  <span>
                    <span className="font-medium">{t(`budget.${part}`)}</span> <span className="text-xs text-soft">{t("budget.aim", { share: aim })}</span>
                  </span>
                  <span className={`num font-semibold ${off ? "text-warn" : ""}`}>{t("budget.share", { share: actual })}</span>
                </p>
                <span className="relative mt-1.5 block h-2 rounded-full bg-tint" aria-hidden>
                  <span
                    className={`block h-full rounded-full ${part === "saved" ? "bg-in" : off ? "bg-warn" : "bg-spending"}`}
                    style={{ width: `${Math.min(100, Math.max(0, actual))}%` }}
                  />
                  <span className="absolute -top-1 h-4 w-0.5 rounded bg-ink/60" style={{ left: `${aim}%` }} />
                </span>
                <p className="num mt-1 flex justify-between gap-2 text-xs text-soft">
                  <span>
                    {euros(parts[part].spent)}
                    {off && <span className="text-warn"> · {t(part === "saved" ? "budget.under" : "budget.over", { share: aim })}</span>}
                  </span>
                  <span>{t("budget.plannedShare", { share: share(parts[part].planned) })}</span>
                </p>
              </li>
            );
          })}
        </ul>
      )}
      {basis > 0 && (
        <p className="mt-3 border-t border-line pt-3 text-sm text-soft">
          {t(data.income_cents > 0 ? "budget.basisIncome" : "budget.basisTypical", { amount: euros(basis) })}
        </p>
      )}
      <p className="mt-2 text-sm text-soft">{t("budget.splitHint")}</p>
    </Panel>
  );
}

function Figure({ label, cents }: { label: string; cents: number }) {
  return (
    <div className="min-w-0">
      <p className={`num font-semibold ${negative(cents)}`}>{euros(cents)}</p>
      <p className="text-xs font-medium text-soft">{label}</p>
    </div>
  );
}

function Group(props: {
  group: EnvelopeGroup;
  month: string;
  open: boolean;
  selected: number | null;
  onToggle: () => void;
  onSelect: (id: number) => void;
}) {
  const { t } = useTranslation();
  const { group } = props;
  const alone = group.rows.length === 1 && group.rows[0]?.category_id === group.id;
  const row = (item: EnvelopeRow, indent: boolean) => (
    <EnvelopeLine
      key={item.category_id}
      row={item}
      label={item.category_id === group.id && !alone ? t("budget.general", { name: group.name }) : item.name}
      month={props.month}
      indent={indent}
      selected={props.selected === item.category_id}
      onSelect={() => props.onSelect(item.category_id)}
    />
  );
  // A category with nothing inside it is shown as a plain line, not a group.
  if (alone && group.rows[0]) return <tbody className="border-b border-line last:border-0">{row(group.rows[0], false)}</tbody>;
  return (
    <tbody className="border-b border-line last:border-0">
      <tr className="bg-tint font-medium">
        <th scope="row" className="px-4 py-1 text-left font-medium">
          <button
            className="flex min-h-10 items-center gap-2 text-left"
            aria-expanded={props.open}
            aria-label={t(props.open ? "budget.collapse" : "budget.expand", { name: group.name })}
            onClick={props.onToggle}
          >
            <svg viewBox="0 0 24 24" className={`size-4 shrink-0 transition-transform ${props.open ? "rotate-90" : ""}`} fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="m9 6 6 6-6 6" />
            </svg>
            {group.name}
          </button>
        </th>
        <td className="num px-2 text-right">{euros(group.planned_cents)}</td>
        <td className="num hidden px-2 text-right sm:table-cell">{euros(group.activity_cents)}</td>
        <td className={`num py-1 pr-4 pl-2 text-right ${negative(group.available_cents)}`}>{euros(group.available_cents)}</td>
      </tr>
      {props.open && group.rows.map((item) => row(item, true))}
    </tbody>
  );
}

function EnvelopeLine(props: {
  row: EnvelopeRow;
  label: string;
  month: string;
  indent: boolean;
  selected: boolean;
  onSelect: () => void;
}) {
  const { t } = useTranslation();
  const { row } = props;
  const overspent = row.available_cents < 0;
  return (
    <tr className={props.selected ? "bg-tint/50" : "hover:bg-page"}>
      <th scope="row" className="px-4 py-1 text-left font-normal">
        <button
          className={`min-h-10 text-left hover:underline sm:min-h-8 ${props.indent ? "pl-6" : ""}`}
          aria-pressed={props.selected}
          onClick={props.onSelect}
        >
          {props.label}
        </button>
        {row.activity_cents !== 0 && (
          <span className={`num block text-xs text-soft sm:hidden ${props.indent ? "pl-6" : ""}`}>
            {t("budget.activity")} {euros(row.activity_cents)}
          </span>
        )}
      </th>
      <td className="px-2 py-1 text-right">
        <Budgeted key={`${props.month}-${row.category_id}-${row.planned_cents}`} row={row} label={props.label} month={props.month} />
      </td>
      <td className={`num hidden px-2 text-right sm:table-cell ${row.activity_cents === 0 ? "text-soft" : ""}`}>
        {row.activity_cents === 0 ? "—" : euros(row.activity_cents)}
      </td>
      <td className={`num py-1 pr-4 pl-2 text-right font-medium ${overspent ? "text-warn" : row.available_cents > 0 ? "text-in" : "font-normal text-soft"}`}>
        {overspent && <Warning />}
        {overspent && <span className="sr-only">{t("budget.overspent")} </span>} {euros(row.available_cents)}
      </td>
    </tr>
  );
}

/** Saved when the field loses focus or Enter is pressed. Empty means nothing budgeted. */
function Budgeted({ row, label, month }: { row: EnvelopeRow; label: string; month: string }) {
  const { t } = useTranslation();
  const shown = row.planned_cents ? centsToInput(row.planned_cents) : "";
  const [text, setText] = useState(shown);
  const [bad, setBad] = useState(false);
  const save = useSave((cents: number) => api(`/envelopes/${month}/${row.category_id}`, "PUT", { amount_cents: cents }));
  const failed = bad || save.isError;

  const commit = () => {
    const cents = text.trim() === "" ? 0 : parseEuros(text);
    if (cents === null || cents < 0) return setBad(true);
    setBad(false);
    if (cents === row.planned_cents) setText(shown);
    else save.mutate(cents);
  };

  return (
    <>
      <input
        className={`num min-h-10 w-24 sm:min-h-8 rounded-md border bg-transparent px-2 text-right hover:border-line focus:border-line focus:bg-card ${failed ? "border-warn" : "border-transparent"}`}
        inputMode="decimal"
        placeholder="0.00"
        aria-label={t("budget.budgetedFor", { name: label })}
        aria-invalid={failed}
        value={text}
        disabled={save.isPending}
        onChange={(event) => {
          setText(event.target.value);
          setBad(false);
        }}
        onBlur={commit}
        onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
      />
      {failed && (
        <span role="alert" className="block text-xs text-warn">
          {bad ? t("budget.amountBad") : save.error?.message}
        </span>
      )}
    </>
  );
}

/** What was spent from one envelope this month, as on BudgE's "Groceries activity" card. */
function Activity({ row, month }: { row: EnvelopeRow; month: string }) {
  const { t } = useTranslation();
  const { start, end } = monthRange(month);
  const list = useGet<TransactionPage>(`/transactions?category_id=${row.category_id}&start=${start}&end=${end}&page_size=20`);
  const items = list.data?.items ?? [];
  return (
    <Panel title={t("budget.activityFor", { name: row.name })}>
      <Problem error={list.error} />
      {list.data && items.length === 0 && <p className="text-sm text-soft">{t("budget.none")}</p>}
      <ul className="divide-y divide-line text-sm">
        {items.map((item) => (
          <li key={item.id} className="flex items-baseline justify-between gap-3 py-2">
            <span className="min-w-0">
              <span className="block truncate">{item.merchant ?? item.description}</span>
              <span className="num text-xs text-soft">{dayMonth(item.date)}</span>
            </span>
            <Amount item={item} />
          </li>
        ))}
      </ul>
      <Link className="link mt-3 inline-block text-sm" to={`/transactions?month=${month}&category=${row.category_id}`}>
        {t("budget.seeAll")}
      </Link>
    </Panel>
  );
}
