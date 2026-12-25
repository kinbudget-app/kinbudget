import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { useCategories, useGet } from "../api/client";
import type { SubscriptionReport, SubscriptionStatus } from "../api/types";
import { dayMonth, euros, householdCurrency, inCurrency, monthName, shortDate } from "../format";
import { Notice, Panel, Problem, Tag } from "./ui";

/** Good news is info; anything to look into is warn. */
const TONES: Record<SubscriptionStatus, "info" | "warn"> = {
  charged: "info",
  price_differs: "warn",
  not_charged: "warn",
  not_due: "info",
  unknown: "info",
  still_charged: "warn",
  cancelled: "info",
  once: "info",
};

export const useSubscriptions = (month: string) => useGet<SubscriptionReport>(`/subscriptions${month ? `?month=${month}` : ""}`);

/** The subscriptions app's list next to what the bank charged, for Analytics. */
export function SubscriptionsSection({ month }: { month: string }) {
  const { t } = useTranslation();
  const report = useSubscriptions(month);
  const categories = useCategories();
  const data = report.data;
  if (!data) return <Problem error={report.error} />;
  if (!data.source)
    return (
      <section className="card p-4 sm:p-5">
        <h2>{t("subs.title")}</h2>
        <p className="mt-1 text-sm text-soft">
          {t("subs.connect")}{" "}
          <Link className="link" to="/plugins">
            {t("subs.connectAction")}
          </Link>
        </p>
      </section>
    );
  const source = data.source.name;
  return (
    <section className="card p-4 sm:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2>{t("subs.title")}</h2>
        {data.per_year_cents > 0 && (
          <p className="num font-medium">
            {t("analytics.total", { amount: euros(Math.round(data.per_year_cents / 12)) })}{" "}
            <span className="font-normal text-soft">· {t("subs.perYear", { amount: euros(data.per_year_cents) })}</span>
          </p>
        )}
      </div>
      <p className="mb-2 text-sm text-soft">{t("subs.from", { name: source })}</p>
      {data.error && <Notice tone="bad">{data.error}</Notice>}
      {!data.error && data.items.length === 0 && <p>{t("subs.none")}</p>}
      <ul className="divide-y divide-line">
        {data.items.map((item, index) => (
          <li key={`${item.name}-${index}`} className={`flex justify-between gap-4 py-2.5 ${item.active ? "" : "opacity-70"}`}>
            <span className="min-w-0">
              <span className="block truncate font-medium">{item.name}</span>
              <span className="block text-sm text-soft">
                {[
                  item.category,
                  t(`subs.every_${item.unit}`, { count: item.every }),
                  item.active && item.next_payment ? t("subs.next", { date: shortDate(item.next_payment) }) : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
              <span className="mt-1 block">
                <Tag tone={TONES[item.status]}>
                  {t(`subs.status.${item.status}`, { amount: item.charged_cents === null ? "" : euros(item.charged_cents) })}
                </Tag>
              </span>
            </span>
            <span className="num shrink-0 font-medium">{inCurrency(item.price_cents, item.currency)}</span>
          </li>
        ))}
      </ul>
      {data.other_currencies > 0 && <p className="mt-2 text-sm text-soft">{t("subs.otherCurrencies", { count: data.other_currencies })}</p>}
      {data.untracked.length > 0 && (
        <div className="mt-4 border-t border-line pt-3">
          <h3 className="font-medium">{t("subs.untracked", { name: source })}</h3>
          <p className="mb-1 text-sm text-soft">{t("subs.untrackedNote")}</p>
          <ul className="divide-y divide-line">
            {data.untracked.map((item) => (
              <li key={item.name} className="flex justify-between gap-4 py-2">
                <span className="min-w-0">
                  <span className="block truncate">{item.name}</span>
                  <span className="block text-sm text-soft">{categories.find((c) => c.id === item.category_id)?.name}</span>
                </span>
                <span className="num shrink-0">{euros(item.typical_cents)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

/** What the subscriptions app says renews this month, for Budget. Nothing without a plugin. */
export function Renewals({ month }: { month: string }) {
  const { t } = useTranslation();
  const data = useSubscriptions(month).data;
  if (!data?.source || data.error) return null;
  return (
    <Panel title={t("subs.renewals", { month: monthName(month) })}>
      {data.renewals.length === 0 ? (
        <p className="text-sm text-soft">{t("subs.renewalsNone")}</p>
      ) : (
        <>
          <ul className="divide-y divide-line text-sm">
            {data.renewals.map((item, index) => (
              <li key={`${item.name}-${item.date}-${index}`} className="flex items-baseline justify-between gap-3 py-2">
                <span className="min-w-0">
                  <span className="block truncate">{item.name}</span>
                  <span className="num text-xs text-soft">{dayMonth(item.date)}</span>
                </span>
                <span className="num shrink-0">{inCurrency(item.price_cents, item.currency)}</span>
              </li>
            ))}
          </ul>
          <p className="mt-2 flex justify-between gap-3 border-t border-line pt-2 text-sm">
            <span>{t("subs.renewalsTotal", { currency: householdCurrency() })}</span>
            <span className="num font-medium">{euros(data.renewals_cents)}</span>
          </p>
        </>
      )}
    </Panel>
  );
}
