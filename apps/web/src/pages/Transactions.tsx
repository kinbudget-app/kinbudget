import { useDeferredValue, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";
import { api, useAccounts, useCategories, useGet, useSave } from "../api/client";
import { KINDS, PAYMENT_METHODS, STATUSES, type CardPaymentSuggestion, type Match, type Transaction, type TransactionPage } from "../api/types";
import { MonthPicker } from "../components/MonthPicker";
import { RuleFromTransaction, type RuleDraft } from "../components/RuleForm";
import { TransactionForm } from "../components/TransactionForm";
import { Amount, CategoryOptions, Check, Choice, Dialog, DialogActions, Empty, Equation, Field, negative, PageHeader, Panel, Problem, Tag } from "../components/ui";
import { euros, monthName, monthRange, shortDate } from "../format";

const PAGE_SIZE = 50;

/** Every transaction, filtered by the URL so a view can be bookmarked, with review queues on top. */
export function Transactions() {
  const { t } = useTranslation();
  const accounts = useAccounts();
  const [params, setParams] = useSearchParams();
  const get = (name: string) => params.get(name) ?? "";
  const set = (changes: Record<string, string>) => {
    setSelected(new Set());
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        next.delete("page");
        for (const [name, value] of Object.entries(changes)) {
          if (value) next.set(name, value);
          else next.delete(name);
        }
        return next;
      },
      { replace: true },
    );
  };

  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [editing, setEditing] = useState<Transaction | "new" | null>(null);
  const [offer, setOffer] = useState<Transaction | null>(null);
  const [ruleFor, setRuleFor] = useState<{ id: number; draft: Partial<RuleDraft> } | null>(null);

  const month = get("month");
  const page = Number(get("page")) || 1;
  const search = useDeferredValue(get("q"));
  const query = new URLSearchParams({ page: String(page), page_size: String(PAGE_SIZE) });
  if (month) for (const [name, value] of Object.entries(monthRange(month))) query.set(name, value);
  for (const name of ["kind", "status", "account", "payment_method"]) if (get(name)) query.set(name, get(name));
  if (get("category") === "none") query.set("uncategorised", "true");
  else if (get("category")) query.set("category_id", get("category"));
  if (search) query.set("q", search);

  const exportQuery = new URLSearchParams(query);
  exportQuery.delete("page");
  exportQuery.delete("page_size");
  const list = useGet<TransactionPage>(`/transactions?${query}`);
  const reviewQuery = new URLSearchParams(query);
  reviewQuery.delete("page");
  reviewQuery.set("status", "unclassified");
  reviewQuery.set("page_size", "1");
  const toReview = useGet<TransactionPage>(`/transactions?${reviewQuery}`).data?.total;
  const categories = useCategories();
  const categoryName = (id: number | null) => categories.find((c) => c.id === id)?.name;
  const items = list.data?.items ?? [];
  const pages = Math.max(1, Math.ceil((list.data?.total ?? 0) / PAGE_SIZE));
  const editable = items.filter((item) => !item.is_mirror);
  const filtered = [...params.keys()].some((name) => name !== "page");

  const bulk = useSave(
    (category: number) => api("/transactions/bulk", "POST", { ids: [...selected], changes: { category_id: category } }),
    () => setSelected(new Set()),
  );
  const toggle = (id: number, on: boolean) =>
    setSelected((old) => {
      const next = new Set(old);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  const saved = (item: Transaction) => {
    const before = editing;
    setEditing(null);
    const classified = item.category_id || item.kind === "transfer" || item.merchant;
    if (before !== "new" && item.is_imported && before?.status !== "confirmed" && classified) setOffer(item);
  };

  return (
    <div className="space-y-5">
      <PageHeader title={t("nav.transactions")}>
        <a className="btn" href={`/api/export/transactions.csv?${exportQuery}`} download>
          {t("tx.export")}
        </a>
        <button className="btn btn-main" onClick={() => setEditing("new")}>
          {t("tx.add")}
        </button>
      </PageHeader>

      <Duplicates />
      <CardPayments />

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="min-w-0 space-y-5">
          <div className="flex flex-wrap items-center gap-3">
            <MonthPicker month={month} onChange={(value) => set({ month: value })} />
            {month && (
              <button className="btn" onClick={() => set({ month: "" })}>
                {t("tx.allDates")}
              </button>
            )}
            <input
              type="search"
              className="field min-w-0 flex-1 basis-60"
              aria-label={t("tx.search")}
              placeholder={t("tx.search")}
              value={get("q")}
              onChange={(event) => set({ q: event.target.value })}
            />
          </div>
          <details className="card px-4 py-1">
            <summary className="min-h-10 py-2 text-sm font-medium">{t("tx.filters")}</summary>
            <div className="grid gap-4 pt-2 pb-4 sm:grid-cols-3 lg:grid-cols-5">
              <Choice label={t("tx.kind")} names="kind" options={KINDS} empty={t("common.all")} value={get("kind") as ""} onChange={(v) => set({ kind: v })} />
              <Choice label={t("tx.status")} names="status" options={STATUSES} empty={t("common.all")} value={get("status") as ""} onChange={(v) => set({ status: v })} />
              <Field label={t("tx.category")}>
                <select className="field" value={get("category")} onChange={(e) => set({ category: e.target.value })}>
                  <option value="">{t("common.all")}</option>
                  <option value="none">{t("tx.uncategorised")}</option>
                  <CategoryOptions />
                </select>
              </Field>
              <Choice label={t("tx.method")} names="method" options={PAYMENT_METHODS} empty={t("common.all")} value={get("payment_method") as ""} onChange={(v) => set({ payment_method: v })} />
              <Choice label={t("tx.account")} names="account" options={(accounts.some((a) => a.type === "credit") ? ["bank", "credit", "cash"] : ["bank", "cash"]) as ("bank" | "cash" | "credit")[]} empty={t("common.all")} value={get("account") as ""} onChange={(v) => set({ account: v })} />
            </div>
          </details>

          <Problem error={list.error} />
          {list.data && (
            <p className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-soft">
              <span>{t("tx.summary", { count: list.data.total })}</span>
            </p>
          )}

          {selected.size > 0 && (
            <div className="card sticky top-2 z-5 flex flex-wrap items-center gap-3 p-3 shadow-md" role="region" aria-live="polite">
              <span className="text-sm font-medium">{t("tx.selected", { count: selected.size })}</span>
              <select
                className="field w-auto flex-1 sm:max-w-60"
                aria-label={t("tx.setCategory")}
                value=""
                disabled={bulk.isPending}
                onChange={(event) => bulk.mutate(Number(event.target.value))}
              >
                <option value="">{t("tx.setCategory")}</option>
                <CategoryOptions />
              </select>
              <button className="btn" onClick={() => setSelected(new Set())}>
                {t("tx.clearSelection")}
              </button>
              <Problem error={bulk.error} />
            </div>
          )}

          {list.isPending && <p className="text-soft">{t("common.loading")}</p>}
          {list.data && items.length === 0 && (
            <Empty
              icon="transactions"
              action={
                filtered ? undefined : (
                  <Link className="btn btn-main" to="/documents">
                    {t("nav.documents")}
                  </Link>
                )
              }
            >
              {filtered ? t("tx.empty") : t("tx.emptyStart")}
            </Empty>
          )}
          {items.length > 0 && (
            <div className="card @container overflow-hidden">
              <div className="border-b border-line px-4">
                <Check
                  label={t("tx.selectAll")}
                  checked={editable.length > 0 && editable.every((item) => selected.has(item.id))}
                  onChange={(on) => setSelected(new Set(on ? editable.map((item) => item.id) : []))}
                />
              </div>
              <ul className="divide-y divide-line">
                {items.map((item) => {
                  const name = item.merchant ?? item.description;
                  const details = [
                    t(`account.${item.account}`),
                    item.payment_method && item.payment_method !== "cash" && t(`method.${item.payment_method}`),
                    item.notes,
                  ].filter(Boolean);
                  return (
                    <li key={item.id} className="flex items-center gap-3 px-4 hover:bg-page">
                      <input
                        type="checkbox"
                        className="size-4.5 shrink-0 accent-accent"
                        aria-label={t("tx.select", { name })}
                        disabled={item.is_mirror}
                        checked={selected.has(item.id)}
                        onChange={(event) => toggle(item.id, event.target.checked)}
                      />
                      <button
                        className="grid min-w-0 flex-1 grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 py-3 text-left @xl:grid-cols-[5.5rem_minmax(0,1fr)_8rem_5.5rem_6.5rem]"
                        onClick={() => setEditing(item)}
                      >
                        <span className="num order-3 text-sm text-soft @xl:order-none">{shortDate(item.date)}</span>
                        <span className="min-w-0">
                          <span className="block truncate font-medium">{name}</span>
                          <span className="block truncate text-sm text-soft">{details.join(" · ")}</span>
                        </span>
                        <span className="hidden truncate text-sm @xl:block">
                          {item.kind === "transfer" ? t("kind.transfer") : (categoryName(item.category_id) ?? "—")}
                        </span>
                        <span className="order-4 justify-self-end @xl:order-none @xl:justify-self-start">
                          <Tag tone={item.status === "unclassified" ? "warn" : "info"}>{t(`status.${item.status}`)}</Tag>
                        </span>
                        <span className="order-2 text-right @xl:order-none">
                          <Amount item={item} />
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
          {pages > 1 && (
            <div className="flex items-center justify-center gap-3 text-sm">
              <button className="btn" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}>
                {t("common.previous")}
              </button>
              {t("tx.page", { page, pages })}
              <button className="btn" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}>
                {t("common.next")}
              </button>
            </div>
          )}

        </div>
        <aside className="order-first space-y-4 lg:order-none lg:sticky lg:top-6">
          <AccountsPanel only={get("account")} />
          {list.data && (
            <div className="hidden lg:block">
              <Panel title={month ? t("tx.activityPanel", { month: monthName(month) }) : t("tx.activityAll")}>
                <dl className="divide-y divide-line text-sm">
                  <Fact label={t("tx.count")} value={String(list.data.total)} />
                  <Fact label={t("tx.toReview")} value={toReview === undefined ? "—" : String(toReview)} />
                  <Fact label={t("tx.income")} value={euros(list.data.income_cents)} />
                  <Fact label={t("tx.spent")} value={euros(list.data.spending_cents)} />
                  <Fact
                    label={t("tx.net")}
                    value={euros(list.data.income_cents - list.data.spending_cents)}
                    tone={negative(list.data.income_cents - list.data.spending_cents)}
                  />
                </dl>
              </Panel>
            </div>
          )}
        </aside>
      </div>

      {editing && <TransactionForm item={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={saved} />}
      {offer && (
        <Dialog title={t("tx.offerTitle")} onClose={() => setOffer(null)}>
          <p className="mb-5 text-soft">{t("tx.offerBody")}</p>
          <DialogActions onCancel={() => setOffer(null)} cancelLabel={t("tx.offerSkip")}>
            <button
              className="btn btn-main"
              onClick={() => {
                const { id, category_id, merchant, kind, payment_method, amount_cents } = offer;
                const usual = amount_cents < 0 ? "expense" : "income";
                setRuleFor({
                  id,
                  draft: { category_id, merchant: merchant ?? "", payment_method, kind: kind === usual ? null : kind },
                });
                setOffer(null);
              }}
            >
              {t("tx.offerAction")}
            </button>
          </DialogActions>
        </Dialog>
      )}
      {ruleFor && <RuleFromTransaction {...ruleFor} onClose={() => setRuleFor(null)} />}
    </div>
  );
}

function Fact({ label, value, tone = "" }: { label: string; value: string; tone?: string }) {
  return (
    <div className="flex justify-between gap-3 py-2">
      <dt className="text-soft">{label}</dt>
      <dd className={`num font-medium ${tone}`}>{value}</dd>
    </div>
  );
}

/** Balance as a sum: where it started, what happened since, where it is now. */
function AccountsPanel({ only }: { only: string }) {
  const { t } = useTranslation();
  const accounts = useAccounts().filter((account) => !only || account.type === only);
  return accounts.map((account) => (
    <Panel key={account.id} title={account.name} main={account.type !== "cash"}>
      {account.base_cents === null ? (
        <p className="text-sm text-soft">{t("tx.noBankBalance")}</p>
      ) : (
        <Equation
          parts={[
            { label: t(account.type !== "cash" ? "tx.statementBalance" : "tx.startingCash"), cents: account.base_cents },
            { label: t(account.type !== "cash" ? "tx.sinceStatement" : "tx.cashMoves"), cents: account.movements_cents },
            { label: t("tx.balance"), cents: account.balance_cents, strong: true },
          ]}
        />
      )}
    </Panel>
  ));
}

/**
 * A queue of rows waiting for a decision: each item with the rows it might be the same as.
 * Used for hand-typed entries a statement has since reported, and for card payments.
 */
function ReviewPanel<T extends { id: number }>(props: {
  title: string;
  body: string;
  items: T[];
  error: Error | null;
  render: (item: T) => ReactNode;
}) {
  if (props.items.length === 0) return null;
  return (
    <section className="rounded-2xl bg-warn-tint p-4">
      <h2 className="text-warn">{props.title}</h2>
      <p className="mb-3 text-sm">{props.body}</p>
      <ul className="space-y-3">
        {props.items.map((item) => (
          <li key={item.id} className="rounded-lg bg-card p-3 text-sm">
            {props.render(item)}
          </li>
        ))}
      </ul>
      <Problem error={props.error} />
    </section>
  );
}

/**
 * One row of a review queue. The row under review is `strong` and shows its amount; each possible
 * match below it is set off by a line and carries the button that accepts it.
 */
function ReviewRow({ item, strong, children }: { item: Transaction; strong?: boolean; children?: ReactNode }) {
  return (
    <div className={`flex flex-wrap items-center justify-between gap-2 ${strong ? "" : "mt-2 border-t border-line pt-2"}`}>
      <span>
        {strong ? <strong>{item.description}</strong> : item.description} · {shortDate(item.date)}
        {strong && (
          <>
            {" · "}
            <Amount item={item} />
          </>
        )}
      </span>
      {children}
    </div>
  );
}

/** A payment to a credit card is on both statements. Pairing the two keeps it out of spending. */
function CardPayments() {
  const { t } = useTranslation();
  const found = useGet<CardPaymentSuggestion[]>("/card-payments").data ?? [];
  const link = useSave((ids: { bank_id: number; card_id: number }) => api("/card-payments", "POST", ids));
  return (
    <ReviewPanel
      title={t("tx.cardTitle")}
      body={t("tx.cardBody")}
      items={found.map((entry) => ({ id: entry.payment.id, ...entry }))}
      error={link.error}
      render={({ payment, candidates }) => (
        <>
          <ReviewRow item={payment} strong />
          {candidates.map((candidate) => (
            <ReviewRow key={candidate.id} item={candidate}>
              <button className="btn" disabled={link.isPending} onClick={() => link.mutate({ bank_id: payment.id, card_id: candidate.id })}>
                {t("tx.cardYes")}
              </button>
            </ReviewRow>
          ))}
        </>
      )}
    />
  );
}

/** Entries typed in by hand that a statement has since reported. Merge them, or keep both. */
function Duplicates() {
  const { t } = useTranslation();
  const matches = useGet<Match[]>("/matches").data ?? [];
  const merge = useSave((ids: { manual_id: number; imported_id: number }) => api("/matches/merge", "POST", ids));
  const keep = useSave((id: number) => api(`/matches/${id}/keep`, "POST"));
  return (
    <ReviewPanel
      title={t("tx.matchTitle")}
      body={t("tx.matchBody")}
      items={matches.map((entry) => ({ id: entry.manual.id, ...entry }))}
      error={merge.error ?? keep.error}
      render={({ manual, candidates }) => (
        <>
          <ReviewRow item={manual} strong>
            <button className="btn" disabled={keep.isPending} onClick={() => keep.mutate(manual.id)}>
              {t("tx.matchNo")}
            </button>
          </ReviewRow>
          {candidates.map((candidate) => (
            <ReviewRow key={candidate.id} item={candidate}>
              <button className="btn" disabled={merge.isPending} onClick={() => merge.mutate({ manual_id: manual.id, imported_id: candidate.id })}>
                {t("tx.matchYes")}
              </button>
            </ReviewRow>
          ))}
        </>
      )}
    />
  );
}
