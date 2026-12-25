import { useTranslation } from "react-i18next";
import { isoDay, monthName, shiftMonth } from "../format";

const Chevron = ({ back }: { back?: boolean }) => (
  <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d={back ? "m15 6-6 6 6 6" : "m9 6 6 6-6 6"} />
  </svg>
);

/**
 * An empty month means all dates. The arrows then start from the current month.
 * With `max`, the next arrow stops at that month, for pages that only show what has happened.
 */
export function MonthPicker({ month, onChange, max }: { month: string; onChange: (month: string) => void; max?: string | null }) {
  const { t } = useTranslation();
  const now = isoDay(new Date()).slice(0, 7);
  const step = "grid size-11 place-items-center text-soft enabled:hover:bg-tint enabled:hover:text-ink disabled:opacity-35 sm:size-10";
  const last = Boolean(max && month && month >= max);
  return (
    <div className="card flex items-center overflow-hidden rounded-lg" role="group" aria-label={t("month.label")}>
      <button className={step} aria-label={t("month.previous")} onClick={() => onChange(month ? shiftMonth(month, -1) : now)}>
        <Chevron back />
      </button>
      <span className="min-w-36 text-center text-sm font-semibold" aria-live="polite">
        {month ? monthName(month) : t("tx.allDates")}
      </span>
      <button className={step} aria-label={t("month.next")} disabled={last} onClick={() => onChange(month ? shiftMonth(month, 1) : now)}>
        <Chevron />
      </button>
    </div>
  );
}
