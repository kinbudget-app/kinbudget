import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useCategories, useGet } from "../api/client";
import { UTILITIES, type Bill, type CustomUtility, type Utility } from "../api/types";
import { BillForm } from "../components/BillForm";
import { UtilityForm } from "../components/UtilityForm";
import { Columns } from "../components/Columns";
import { Payments } from "../components/Payments";
import { Empty, Field, Notice, PageHeader, Problem, Tag } from "../components/ui";
import { axisEuros, euros, percent, quantity, shortDate, shortMonth, unitPrice } from "../format";

const MEASURES = ["costPerDay", "usePerDay", "billCost", "billUse"] as const;
type Measure = (typeof MEASURES)[number];
const CHARTED = 24;

// The spending category behind each built-in view. Only the first three also have bills.
const VIEWS = {
  electricity: "Electricity",
  water: "Water",
  gas: "Gas",
  waterHeating: "Water heating",
  internet: "Internet and phone",
} as const;
type BuiltIn = keyof typeof VIEWS;
// A built-in view, or "custom-<id>" for a utility the household added.
type View = BuiltIn | `custom-${number}`;
const billed = (view: View): view is Utility => (UTILITIES as readonly string[]).includes(view);
const customView = (id: number): View => `custom-${id}`;

/** What was paid for each utility, and how consumption and price changed from bill to bill. */
export default function Utilities() {
  const { t } = useTranslation();
  const [view, setView] = useState<View>("electricity");
  const [editing, setEditing] = useState<Bill | "new" | null>(null);
  const [changing, setChanging] = useState<CustomUtility | "new" | null>(null);
  const categories = useCategories();
  const customs = useGet<CustomUtility[]>("/utilities").data ?? [];
  const custom = customs.find((c) => customView(c.id) === view) ?? null;
  const utility = billed(view) ? view : null;
  const builtIn = view in VIEWS ? (view as BuiltIn) : null;
  // A custom utility keeps bills only when it has a unit.
  const takesBills = utility !== null || Boolean(custom?.unit);
  const list = useGet<Bill[]>("/bills");
  const bills =
    list.data?.filter((b) => (custom ? b.custom_utility_id === custom.id : utility !== null && b.utility === utility)) ?? [];
  const latest = bills[0];
  const name = custom ? custom.name : t(`utility.${builtIn ?? "electricity"}`);
  const categoryId = custom ? custom.category_id : categories.find((c) => c.name === VIEWS[builtIn ?? "electricity"])?.id;

  return (
    <div className="space-y-6">
      <PageHeader title={t("nav.utilities")}>
        {custom && (
          <button className="btn" onClick={() => setChanging(custom)}>
            {t("utilities.edit")}
          </button>
        )}
        {takesBills && (
          <button className="btn btn-main" onClick={() => setEditing("new")}>
            {t("bills.add")}
          </button>
        )}
      </PageHeader>
      <div className="flex flex-wrap gap-2">
        {(Object.keys(VIEWS) as BuiltIn[]).map((v) => (
          <button key={v} className={`btn ${v === view ? "btn-main" : ""}`} aria-pressed={v === view} onClick={() => setView(v)}>
            {t(`utility.${v}`)}
          </button>
        ))}
        {customs.map((c) => {
          const v = customView(c.id);
          return (
            <button key={v} className={`btn ${v === view ? "btn-main" : ""}`} aria-pressed={v === view} onClick={() => setView(v)}>
              {c.name}
            </button>
          );
        })}
        <button className="btn" onClick={() => setChanging("new")}>
          {t("utilities.add")}
        </button>
      </div>
      {custom && !custom.unit && <p className="text-sm text-soft">{t("utilities.paymentsOnly")}</p>}
      <Payments key={view} id={categoryId} name={name.toLowerCase()} />
      <Problem error={list.error} />
      {list.isPending && <p className="text-soft">{t("common.loading")}</p>}
      {takesBills && list.data && !latest && <Empty icon="utilities">{t("bills.empty", { name: name.toLowerCase() })}</Empty>}
      {latest && (
        <>
          <Latest bill={latest} />
          <History bills={bills.slice(0, CHARTED).reverse()} />
          <section className="space-y-3">
            <h2>{t("bills.all")}</h2>
            <ul className="card divide-y divide-line overflow-hidden">
              {bills.map((bill) => (
                <li key={bill.id} className="flex items-center gap-3 px-4 py-3">
                  <button
                    className="flex min-w-0 flex-1 items-center justify-between gap-4 text-left"
                    aria-label={t("bills.edit", { period: period(bill) })}
                    onClick={() => setEditing(bill)}
                  >
                    <span className="min-w-0">
                      <span className="block font-medium">{period(bill)}</span>
                      <span className="block text-sm text-soft">
                        {bill.provider} · {quantity(bill.consumption_milli)} {t(`unit.${bill.unit}`)} · {t("bills.days", { count: bill.days })}
                      </span>
                      {bill.estimated && <Tag tone="warn">{t("bills.estimated")}</Tag>}
                    </span>
                    <span className="num font-medium">{euros(bill.total_cents)}</span>
                  </button>
                  {bill.has_file && (
                    <a className="link text-sm" href={`/api/bills/${bill.id}/file`} target="_blank" rel="noreferrer">
                      {t("bills.openFile")}
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
      {editing && takesBills && (
        <BillForm
          item={editing === "new" ? null : editing}
          utility={utility}
          custom={custom}
          provider={latest?.provider ?? ""}
          onClose={() => setEditing(null)}
          onSaved={(saved) => {
            if (saved) setView(saved);
            setEditing(null);
          }}
        />
      )}
      {changing && (
        <UtilityForm
          item={changing === "new" ? null : changing}
          onClose={() => setChanging(null)}
          onSaved={(saved) => {
            setView(customView(saved.id));
            setChanging(null);
          }}
          onDeleted={() => {
            setView("electricity");
            setChanging(null);
          }}
        />
      )}
    </div>
  );
}

const period = (bill: Bill) => `${shortDate(bill.period_start)} – ${shortDate(bill.period_end)}`;

/** The newest bill, compared with the one before it. */
function Latest({ bill }: { bill: Bill }) {
  const { t } = useTranslation();
  const change = bill.change;
  const unit = t(`unit.${bill.unit}`);
  const rows = [
    {
      name: t("bills.cost"),
      bill: euros(bill.total_cents),
      billChange: change?.cost,
      day: euros(bill.cost_per_day_cents),
      dayChange: change?.cost_per_day,
    },
    {
      name: t("bills.use"),
      bill: `${quantity(bill.consumption_milli)} ${unit}`,
      billChange: change?.consumption,
      day: `${quantity(bill.consumption_per_day_milli)} ${unit}`,
      dayChange: change?.consumption_per_day,
    },
  ];
  const moved = (tenths: number | null | undefined) =>
    tenths == null ? null : <span className="num block text-xs text-soft">{percent(tenths)}</span>;

  return (
    <section className="card p-4 sm:p-5">
      <h2>{t("bills.latest")}</h2>
      <p className="mb-3 text-sm text-soft">
        {period(bill)}. {change ? t("bills.against", { start: shortDate(change.previous_start), end: shortDate(change.previous_end) }) : t("bills.first")}
      </p>
      <table className="w-full text-sm">
        <thead className="text-soft">
          <tr>
            <td />
            <th className="py-1 text-right font-medium">{t("bills.perBill")}</th>
            <th className="text-right font-medium">{t("bills.perDay")}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((row) => (
            <tr key={row.name}>
              <th className="py-2 text-left font-medium">{row.name}</th>
              <td className="py-2 text-right">
                <span className="num font-medium">{row.bill}</span>
                {moved(row.billChange)}
              </td>
              <td className="py-2 text-right">
                <span className="num font-medium">{row.day}</span>
                {moved(row.dayChange)}
              </td>
            </tr>
          ))}
          {bill.unit_price_millicents !== null && (
            <tr>
              <th className="py-2 text-left font-medium">{t("bills.price", { unit })}</th>
              <td className="py-2 text-right">
                <span className="num font-medium">{unitPrice(bill.unit_price_millicents)}</span>
                {moved(change?.unit_price)}
              </td>
              <td />
            </tr>
          )}
        </tbody>
      </table>
      {change?.consumption_effect_cents != null && change.price_effect_cents != null && (
        <div className="mt-3 rounded-lg bg-page px-4 py-3 text-sm">
          <p className="font-medium">{t("bills.why")}</p>
          <p className="flex justify-between gap-3">
            <span>{t("bills.fromUse")}</span> <span className="num">{signed(change.consumption_effect_cents)}</span>
          </p>
          <p className="flex justify-between gap-3">
            <span>{t("bills.fromPrice")}</span> <span className="num">{signed(change.price_effect_cents)}</span>
          </p>
        </div>
      )}
      {change && (bill.estimated || change.previous_estimated) && (
        <div className="mt-3">
          <Notice tone="warn">{t("bills.guess")}</Notice>
        </div>
      )}
    </section>
  );
}

const signed = (cents: number) => (cents > 0 ? `+${euros(cents)}` : euros(cents));

function History({ bills }: { bills: Bill[] }) {
  const { t } = useTranslation();
  const [measure, setMeasure] = useState<Measure>("costPerDay");
  const uses = measure === "usePerDay" || measure === "billUse";
  // Quantities in different units cannot share an axis, so only the newest unit is drawn.
  const unit = bills[bills.length - 1]?.unit ?? "kwh";
  const shown = uses ? bills.filter((b) => b.unit === unit) : bills;
  const value = (b: Bill) =>
    ({ costPerDay: b.cost_per_day_cents, usePerDay: b.consumption_per_day_milli, billCost: b.total_cents, billUse: b.consumption_milli })[measure];
  const named = (end: string) => `${shortMonth(end.slice(0, 7))}${shown.find((b) => b.period_end === end)?.estimated ? " *" : ""}`;
  const written = (n: number) => (uses ? `${quantity(n)} ${t(`unit.${unit}`)}` : euros(n));

  return (
    <section className="card p-4 sm:p-5">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
        <h2>{t("bills.history")}</h2>
        <Field label={t("bills.measure")}>
          <select className="field" value={measure} onChange={(e) => setMeasure(e.target.value as Measure)}>
            {MEASURES.map((m) => (
              <option key={m} value={m}>
                {t(`bills.${m}`)}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Columns
        label={t(`bills.${measure}`)}
        series={[{ key: "value", name: t(`bills.${measure}`), color: "var(--series-spending)" }]}
        rows={shown.map((b) => ({ month: b.period_end, value: value(b) }))}
        format={written}
        // A day's cost is often only a few euros, so whole euros would repeat on the axis.
        axis={uses ? quantity : measure === "costPerDay" ? euros : axisEuros}
        tick={named}
        heading={(end) => shortDate(end)}
      />
      {shown.some((b) => b.estimated) && <p className="text-sm text-soft">{t("bills.starred")}</p>}
    </section>
  );
}
