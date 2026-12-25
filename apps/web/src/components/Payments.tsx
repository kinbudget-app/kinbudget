import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useGet } from "../api/client";
import type { Transaction, TransactionPage } from "../api/types";
import { euros, monthName, shortDate } from "../format";
import { Columns } from "./Columns";
import { TransactionForm } from "./TransactionForm";
import { Empty, Problem } from "./ui";

/** What the statements show as paid for one utility category. */
export function Payments({ id, name }: { id: number | undefined; name: string }) {
  const { t } = useTranslation();
  const list = useGet<TransactionPage>(`/transactions?kind=expense&page_size=200&category_id=${id}`, id !== undefined);
  const [open, setOpen] = useState<Transaction | null>(null);
  const items = list.data?.items ?? [];
  const months = byMonth(items);
  const paid = months.filter((m) => m.value !== 0);
  const average = paid.length ? Math.round(paid.reduce((sum, m) => sum + m.value, 0) / paid.length) : 0;
  const latest = items[0];

  return (
    <section className="card p-4 sm:p-5">
      <h2 className="mb-3">{t("payments.title")}</h2>
      <Problem error={list.error} />
      {list.data && !latest && <Empty icon="utilities" compact>{t("payments.none", { name })}</Empty>}
      {latest && (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3">
            <div>
              <p className="text-sm text-soft">{t("payments.last")}</p>
              <p className="num text-lg font-semibold">{euros(-latest.amount_cents)}</p>
              <p className="text-xs text-soft">{shortDate(latest.date)}</p>
            </div>
            <div>
              <p className="text-sm text-soft">{t("payments.average")}</p>
              <p className="num text-lg font-semibold">{euros(average)}</p>
              <p className="text-xs text-soft">{t("payments.averageNote", { count: paid.length })}</p>
            </div>
          </div>
          <Columns
            label={t("payments.chart")}
            series={[{ key: "value", name: t("payments.chart"), color: "var(--series-spending)" }]}
            rows={months.slice(-24)}
            heading={monthName}
          />
          <ul className="mt-3 divide-y divide-line">
            {items.map((item) => (
              <li key={item.id}>
                <button className="flex w-full items-center justify-between gap-4 py-3 text-left" onClick={() => setOpen(item)}>
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{item.merchant ?? item.description}</span>
                    <span className="block text-sm text-soft">{shortDate(item.date)}</span>
                  </span>
                  <span className="num font-medium">{euros(-item.amount_cents)}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      {open && <TransactionForm item={open} onClose={() => setOpen(null)} onSaved={() => setOpen(null)} />}
    </section>
  );
}

/** Totals in cents for each month from the first payment to the last, including empty ones. */
function byMonth(items: Transaction[]) {
  const totals = new Map<string, number>();
  for (const item of items) {
    const month = item.date.slice(0, 7);
    totals.set(month, (totals.get(month) ?? 0) - item.amount_cents);
  }
  const keys = [...totals.keys()].sort();
  const rows: { month: string; value: number }[] = [];
  let [year = 0, month = 0] = (keys[0] ?? "").split("-").map(Number);
  for (let key = keys[0]; key && key <= (keys[keys.length - 1] ?? ""); ) {
    rows.push({ month: key, value: totals.get(key) ?? 0 });
    [year, month] = month === 12 ? [year + 1, 1] : [year, month + 1];
    key = `${year}-${String(month).padStart(2, "0")}`;
  }
  return rows;
}
