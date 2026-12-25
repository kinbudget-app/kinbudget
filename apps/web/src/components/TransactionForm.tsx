import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, useAccounts, useCategories, useSave } from "../api/client";
import { KINDS, PAYMENT_METHODS, type Transaction } from "../api/types";
import { centsToInput, isoDay, parseEuros, shortDate } from "../format";
import { Amount, CategoryOptions, Check, Choice, Dialog, DialogActions, Field, Form, Notice, Problem } from "./ui";

interface Props {
  item: Transaction | null; // null adds a new one
  onClose: () => void;
  onSaved: (item: Transaction) => void;
}

/** Add an entry by hand, or classify one. The bank's own date, amount and text are never editable. */
export function TransactionForm({ item, onClose, onSaved }: Props) {
  const { t } = useTranslation();
  const categories = useCategories();
  const all = useAccounts();

  const [account, setAccount] = useState(item?.account ?? "cash");
  const [bankId, setBankId] = useState<number | null>(null);
  const hasCards = all.some((a) => a.type === "credit");
  const banks = all.filter((a) => a.type === account); // the accounts of the chosen type
  const [date, setDate] = useState(item?.date ?? isoDay(new Date()));
  const [description, setDescription] = useState(item?.description ?? "");
  const [amount, setAmount] = useState(item ? centsToInput(item.amount_cents) : "");
  const [incoming, setIncoming] = useState((item?.amount_cents ?? -1) > 0);
  const [kind, setKind] = useState(item?.kind ?? "expense");
  const [method, setMethod] = useState(item?.payment_method ?? null);
  const [category, setCategory] = useState(item?.category_id ?? null);
  const [merchant, setMerchant] = useState(item?.merchant ?? "");
  const [nonDiscretionary, setNonDiscretionary] = useState(item?.non_discretionary ?? false);
  const [recurring, setRecurring] = useState(item?.recurring ?? false);
  const [notes, setNotes] = useState(item?.notes ?? "");

  const size = parseEuros(amount);
  const own = !item?.is_imported; // the bank's date, amount and text cannot be changed
  const positive = kind === "income" || (kind === "expense" && incoming) || (kind === "transfer" && incoming);

  const save = useSave(() => {
    const fields = { kind, payment_method: method, category_id: category, merchant, non_discretionary: nonDiscretionary, recurring, notes };
    const facts = { date, description, amount_cents: positive ? (size ?? 0) : -(size ?? 0) };
    if (item) return api<Transaction>(`/transactions/${item.id}`, "PATCH", own ? { ...fields, ...facts } : fields);
    // Cash has one account. For a bank or card, the one chosen, or the first of that type.
    const accountId = account === "cash" ? undefined : (bankId ?? banks[0]?.id);
    return api<Transaction>("/transactions", "POST", { account, account_id: accountId, ...fields, ...facts });
  }, onSaved);
  const remove = useSave(() => api(`/transactions/${item?.id}`, "DELETE"), onClose);
  const unpair = useSave(() => api(`/card-payments/${item?.id}`, "DELETE"), onClose);

  if (item?.is_mirror) {
    return (
      <Dialog title={t("tx.editTitle")} onClose={onClose}>
        <Notice>{t("tx.mirrorNote")}</Notice>
        <button className="btn mt-4 w-full" onClick={onClose}>
          {t("common.close")}
        </button>
      </Dialog>
    );
  }

  return (
    <Dialog title={t(item ? "tx.editTitle" : "tx.addTitle")} onClose={onClose}>
      <Form className="space-y-4" onSubmit={() => save.mutate(undefined)}>
        {item?.card_payment && (
          <Notice>
            <p>{t("tx.cardPaid")}</p>
            <button type="button" className="btn mt-2" disabled={unpair.isPending} onClick={() => unpair.mutate(undefined)}>
              {t("tx.cardUndo")}
            </button>
            <Problem error={unpair.error} />
          </Notice>
        )}
        {item && !own ? (
          <div className="rounded-lg bg-page px-4 py-3">
            <p className="text-sm text-soft">{t("tx.bankText")}</p>
            <p className="font-medium break-words">{item.description}</p>
            <p className="mt-1 flex justify-between text-sm">
              <span>{shortDate(item.date)}</span> <Amount item={item} />
            </p>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            {!item && (
              <Choice
                label={t("tx.account")}
                names="account"
                options={kind === "transfer" ? ["bank"] : hasCards ? ["cash", "bank", "credit"] : ["cash", "bank"]}
                value={account}
                onChange={(v) => {
                  if (!v) return;
                  setAccount(v);
                  setBankId(null);
                }}
              />
            )}
            {!item && account !== "cash" && banks.length > 1 && (
              <Field label={t("tx.bankAccount")}>
                <select className="field" value={bankId ?? banks[0]?.id} onChange={(e) => setBankId(Number(e.target.value))}>
                  {banks.map((bank) => (
                    <option key={bank.id} value={bank.id}>
                      {bank.name}
                    </option>
                  ))}
                </select>
              </Field>
            )}
            <Field label={t("common.date")}>
              <input className="field" type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
            </Field>
            <Field label={t("common.amount")} hint={amount && !size ? t("tx.amountBad") : t("tx.amountHint")}>
              <input className="field num" inputMode="decimal" required value={amount} onChange={(e) => setAmount(e.target.value.replace("-", ""))} />
            </Field>
            <Field label={t("common.description")}>
              <input className="field" required maxLength={300} value={description} onChange={(e) => setDescription(e.target.value)} />
            </Field>
          </div>
        )}

        <div className="grid gap-4 sm:grid-cols-2">
          <Choice
            label={t("tx.kind")}
            names="kind"
            options={item && !own && item.amount_cents < 0 ? KINDS.filter((k) => k !== "income") : KINDS}
            value={kind}
            onChange={(v) => {
              if (!v) return;
              setKind(v);
              if (v === "transfer") {
                setAccount("bank");
                setCategory(null);
              }
            }}
          />
          {account !== "cash" && (
            <Choice
              label={t("tx.method")}
              names="method"
              options={PAYMENT_METHODS.filter((m) => m !== "cash")}
              empty={t("tx.unknownMethod")}
              value={method ?? ""}
              onChange={(v) => setMethod(v || null)}
            />
          )}
          {kind !== "transfer" && (
            <Field label={t("tx.category")}>
              <select
                className="field"
                value={category ?? ""}
                onChange={(e) => {
                  const chosen = categories.find((c) => c.id === Number(e.target.value));
                  setCategory(chosen?.id ?? null);
                  setNonDiscretionary(chosen?.non_discretionary ?? false);
                }}
              >
                <option value="">{t("common.none")}</option>
                <CategoryOptions />
              </select>
            </Field>
          )}
          <Field label={t("tx.merchant")}>
            <input className="field" maxLength={200} value={merchant} onChange={(e) => setMerchant(e.target.value)} />
          </Field>
        </div>
        {kind === "transfer" && method === "atm" && <Notice>{t("tx.withdrawalNote")}</Notice>}
        <div className="flex flex-wrap gap-x-6">
          {kind === "expense" && own && <Check label={t("tx.refund")} checked={incoming} onChange={setIncoming} />}
          {kind !== "transfer" && <Check label={t("tx.nonDiscretionary")} hint={t("tx.nonDiscretionaryHint")} checked={nonDiscretionary} onChange={setNonDiscretionary} />}
          <Check label={t("tx.recurring")} checked={recurring} onChange={setRecurring} />
        </div>
        <Field label={t("tx.notes")}>
          <textarea className="field py-2" rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        <Problem error={save.error ?? remove.error} />
        <DialogActions
          onCancel={onClose}
          danger={
            item &&
            own && (
              <button type="button" className="btn btn-bad" disabled={remove.isPending} onClick={() => remove.mutate(undefined)}>
                {t("common.delete")}
              </button>
            )
          }
        >
          <button className="btn btn-main" disabled={save.isPending || (own && !size)}>
            {t("common.save")}
          </button>
        </DialogActions>
      </Form>
    </Dialog>
  );
}
