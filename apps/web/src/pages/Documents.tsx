import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";
import { api, useAccounts, useGet, useSave } from "../api/client";
import type { CsvPreview, MailStatus, Statement, StatementDetail, StatementList } from "../api/types";
import { CsvImport } from "../components/CsvImport";
import { Empty, Notice, PageHeader, Problem, Tag } from "../components/ui";
import { dateTime, euros, shortDate } from "../format";

const ready = (item: Statement) => item.status === "draft" && item.problems.length === 0;

/** Bank statements: upload a PDF or CSV, see which are added, and spot months that are missing. */
export function Documents() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const file = useRef<HTMLInputElement>(null);
  const list = useGet<StatementList>("/statements");
  const banks = useAccounts().filter((a) => a.type !== "cash"); // banks and cards have statements
  const [account, setAccount] = useState<number | null>(null);
  const target = account ?? banks[0]?.id;
  const nameOf = (id: number) => banks.find((a) => a.id === id)?.name ?? "";
  const status = useGet<MailStatus>("/mail").data;
  // Email import is a feature flag. Off means the page shows manual upload only.
  const mail = status?.enabled ? status : undefined;
  const items = list.data?.items ?? [];
  const waiting = items.filter(ready);
  const skipped = mail?.messages.filter((m) => m.status === "rejected" || m.status === "failed") ?? [];

  const upload = useSave(
    (chosen: File) => {
      const form = new FormData();
      form.append("file", chosen);
      return api<StatementDetail>(`/statements${banks.length > 1 && target ? `?account_id=${target}` : ""}`, "POST", form);
    },
    (draft) => navigate(`/documents/${draft.id}`),
  );
  const csvInput = useRef<HTMLInputElement>(null);
  const [csv, setCsv] = useState<{ file: File; preview: CsvPreview } | null>(null);
  const readCsv = useSave(
    async (chosen: File) => {
      const form = new FormData();
      form.append("file", chosen);
      return { file: chosen, preview: await api<CsvPreview>(`/statements/csv/preview${target ? `?account_id=${target}` : ""}`, "POST", form) };
    },
    setCsv,
  );
  const check = useSave(() => api<{ added: number }>("/mail/check", "POST"));
  const addAll = useSave(async () => {
    const oldestFirst = [...waiting].sort((a, b) => (a.period_start ?? "").localeCompare(b.period_start ?? ""));
    for (const item of oldestFirst) await api(`/statements/${item.id}/commit`, "POST");
  });

  return (
    <div className="space-y-5">
      <PageHeader title={t("nav.documents")} />
      <div className="flex flex-wrap items-center gap-3">
        {mail?.configured && (
          <button className="btn btn-main" disabled={check.isPending} onClick={() => check.mutate(undefined)}>
            {t(check.isPending ? "docs.checking" : "docs.check")}
          </button>
        )}
        {banks.length > 1 && (
          <select className="field w-auto" aria-label={t("docs.account")} value={target} onChange={(e) => setAccount(Number(e.target.value))}>
            {banks.map((bank) => (
              <option key={bank.id} value={bank.id}>
                {bank.name}
              </option>
            ))}
          </select>
        )}
        <button className="btn" disabled={upload.isPending} onClick={() => file.current?.click()}>
          {t("docs.upload")}
        </button>
        <button className="btn" disabled={readCsv.isPending} onClick={() => csvInput.current?.click()}>
          {t("docs.uploadCsv")}
        </button>
        <input
          ref={csvInput}
          type="file"
          accept=".csv,.txt,text/csv,text/plain"
          className="hidden"
          aria-label={t("docs.uploadCsv")}
          onChange={(event) => {
            const chosen = event.target.files?.[0];
            event.target.value = "";
            if (chosen) readCsv.mutate(chosen);
          }}
        />
        <input
          ref={file}
          type="file"
          accept="application/pdf,.pdf"
          className="hidden"
          aria-label={t("docs.upload")}
          onChange={(event) => {
            const chosen = event.target.files?.[0];
            event.target.value = "";
            if (chosen) upload.mutate(chosen);
          }}
        />
        {mail && (
          <p className="text-sm text-soft">
            {!mail.configured
              ? t("docs.notConfigured")
              : mail.succeeded_at
                ? t("docs.lastCheck", { when: dateTime(mail.succeeded_at) })
                : t("docs.never")}
          </p>
        )}
      </div>
      <Problem error={upload.error ?? readCsv.error ?? check.error ?? addAll.error ?? list.error} />
      {csv && target && (
        <CsvImport
          file={csv.file}
          accountId={target}
          preview={csv.preview}
          onClose={() => setCsv(null)}
          onDone={(draft) => navigate(`/documents/${draft.id}`)}
        />
      )}
      {mail?.error && !check.error && <Notice tone="warn">{mail.error}</Notice>}
      {check.data && <Notice>{t("docs.checked", { count: check.data.added })}</Notice>}
      {list.data?.missing.map((gap) => (
        <Notice key={`${gap.account_id}-${gap.start}`} tone="warn">
          {banks.length > 1 && `${nameOf(gap.account_id)}: `}
          {t("docs.missing", { start: shortDate(gap.start), end: shortDate(gap.end) })}
        </Notice>
      ))}

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2>{t("docs.statements")}</h2>
          {waiting.length > 0 && (
            <button className="btn btn-main" disabled={addAll.isPending} onClick={() => addAll.mutate(undefined)}>
              {t("docs.addAll", { count: waiting.length })}
            </button>
          )}
        </div>
        {list.data && items.length === 0 && <Empty icon="documents">{t("docs.empty")}</Empty>}
        {items.length > 0 && (
          <ul className="card divide-y divide-line overflow-hidden">
            {items.map((item) => (
              <li key={item.id}>
                <Link to={`/documents/${item.id}`} className="flex items-center justify-between gap-4 px-4 py-3 hover:bg-page">
                  <span className="min-w-0">
                    <span className="block font-medium">
                      {item.period_start && item.period_end
                        ? `${shortDate(item.period_start)} – ${shortDate(item.period_end)}`
                        : t("docs.unknown")}
                    </span>
                    <span className="block text-sm text-soft">
                      {banks.length > 1 && `${nameOf(item.account_id)} · `}
                      {t("docs.rows", { count: item.line_count })} · {t(item.source === "email" ? "docs.email" : "docs.uploadSource")}
                      {item.closing_cents !== null && ` · ${euros(item.closing_cents)}`}
                    </span>
                  </span>
                  <StatusTag item={item} />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      {skipped.length > 0 && (
        <section className="space-y-3">
          <h2>{t("docs.mailProblems")}</h2>
          <ul className="card divide-y divide-line text-sm">
            {skipped.map((message) => (
              <li key={message.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
                <span>
                  {message.received_at && dateTime(message.received_at)} {message.detail}
                </span>
                <Tag tone="warn">{t(`mail.${message.status}`)}</Tag>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

export function StatusTag({ item }: { item: Statement }) {
  const { t } = useTranslation();
  if (item.status !== "committed" && item.problems.length > 0) return <Tag tone="bad">{t("docs.problem")}</Tag>;
  return <Tag tone={item.status === "committed" ? "info" : "warn"}>{t(`docs.${item.status}`)}</Tag>;
}
