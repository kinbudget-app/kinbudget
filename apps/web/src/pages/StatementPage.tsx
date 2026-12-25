import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";
import { api, useGet, useSave } from "../api/client";
import type { StatementDetail } from "../api/types";
import { ConfirmDialog, Notice, Problem } from "../components/ui";
import { dayMonth, euros, shortDate, signedEuros } from "../format";
import { StatusTag } from "./Documents";

/** One statement: every line checked against the balance, then added to or taken out of the ledger. */
export function StatementPage() {
  const { t } = useTranslation();
  const { id } = useParams();
  const navigate = useNavigate();
  const { data: item, error } = useGet<StatementDetail>(`/statements/${id}`);
  const [asking, setAsking] = useState<"revert" | "discard" | null>(null);
  const commit = useSave(() => api(`/statements/${id}/commit`, "POST"));
  const revert = useSave(
    () => api(`/statements/${id}/revert`, "POST"),
    () => setAsking(null),
  );
  const discard = useSave(
    () => api(`/statements/${id}`, "DELETE"),
    () => navigate("/documents", { replace: true }),
  );

  if (!item) return error ? <Problem error={error} /> : <p className="text-soft">{t("common.loading")}</p>;
  const added = item.status === "committed";
  const good = item.problems.length === 0;
  return (
    <div className="space-y-5">
      <Link className="link text-sm" to="/documents">
        {t("docs.back")}
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1>
          {item.period_start && item.period_end
            ? `${shortDate(item.period_start)} – ${shortDate(item.period_end)}`
            : t("docs.unknown")}
        </h1>
        <StatusTag item={item} />
      </div>

      {good ? (
        <Notice>{t("docs.reconciled")}</Notice>
      ) : (
        <Notice tone="bad">
          <p className="font-medium">{t("docs.problems")}</p>
          <ul className="list-disc pl-5">
            {item.problems.slice(0, 10).map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </Notice>
      )}
      {item.warnings.map((warning) => (
        <Notice key={warning} tone="warn">
          {warning}
        </Notice>
      ))}
      <Problem error={commit.error} />

      <div className="flex flex-wrap gap-2">
        {!added && (
          <button className="btn btn-main" disabled={!good || commit.isPending} onClick={() => commit.mutate(undefined)}>
            {t("docs.commit")}
          </button>
        )}
        <a className="btn" href={`/api/statements/${item.id}/file`} target="_blank" rel="noreferrer">
          {t("docs.open")}
        </a>
        <button className="btn btn-bad" onClick={() => setAsking(added ? "revert" : "discard")}>
          {t(added ? "docs.revert" : "docs.discard")}
        </button>
      </div>

      <dl className="flex flex-wrap gap-x-10 gap-y-3">
        {item.number && (
          <div>
            <dt className="sr-only">№</dt>
            <dd className="text-sm text-soft">{t("docs.number", { number: item.number })}</dd>
            <dd className="font-medium">{t("docs.rows", { count: item.line_count })}</dd>
          </div>
        )}
        {(["opening", "closing"] as const).map((name) => {
          const cents = item[`${name}_cents`];
          return (
            cents !== null && (
              <div key={name}>
                <dt className="text-sm text-soft">{t(`docs.${name}`)}</dt>
                <dd className="num font-medium">{euros(cents)}</dd>
              </div>
            )
          );
        })}
      </dl>

      <div className="card overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-b border-line text-left text-soft">
            <tr className="[&>th]:px-3 [&>th]:py-2.5 sm:[&>th]:px-4 [&>th]:font-medium">
              <th>{t("common.date")}</th>
              <th>{t("common.description")}</th>
              <th className="text-right">{t("common.amount")}</th>
              <th className="hidden text-right sm:table-cell">{t("docs.balance")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {item.lines.map((line) => (
              <tr key={`${line.page}-${line.row}`} className="[&>td]:px-3 [&>td]:py-2 sm:[&>td]:px-4">
                <td className="num">{dayMonth(line.booking_date)}</td>
                <td className="wrap-anywhere">{line.description}</td>
                <td className={`num text-right ${line.amount_cents > 0 ? "text-in" : ""}`}>{signedEuros(line.amount_cents)}</td>
                <td className="num hidden text-right text-soft sm:table-cell">{euros(line.balance_cents)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {item.holds.length > 0 && (
        <details className="card px-4 py-3">
          <summary className="font-medium">
            {t("docs.holds")} ({item.holds.length})
          </summary>
          <p className="mt-1 text-sm text-soft">{t("docs.holdsNote")}</p>
          <ul className="mt-3 space-y-1 text-sm">
            {item.holds.map((hold, index) => (
              <li key={index} className="flex justify-between gap-4">
                <span>
                  {shortDate(hold.booking_date)} · {hold.description}
                </span>
                <span className="num">{euros(hold.amount_cents)}</span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {asking && (
        <ConfirmDialog
          title={t(`docs.${asking}`)}
          action={t(`docs.${asking}`)}
          pending={revert.isPending || discard.isPending}
          error={revert.error ?? discard.error}
          onConfirm={() => (asking === "revert" ? revert : discard).mutate(undefined)}
          onClose={() => setAsking(null)}
        >
          <p>{t(`docs.${asking}Confirm`)}</p>
          {asking === "revert" && item.confirmed_count > 0 && <Notice tone="warn">{t("docs.revertLoses", { count: item.confirmed_count })}</Notice>}
        </ConfirmDialog>
      )}
    </div>
  );
}
