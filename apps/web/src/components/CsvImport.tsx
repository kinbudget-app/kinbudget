import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, useSave } from "../api/client";
import type { CsvMapping, CsvPreview, StatementDetail } from "../api/types";
import { parseEuros } from "../format";
import { Check, Dialog, DialogActions, Field, Form, Notice, Problem } from "./ui";

const DATE_FORMATS = ["%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y"];
const NONE = "";

const FALLBACK: CsvMapping = {
  delimiter: ",",
  has_header: true,
  date: 0,
  value_date: null,
  description: [1],
  amounts: "amount",
  amount: 2,
  debit: null,
  credit: null,
  balance: null,
  date_format: "%d/%m/%Y",
  decimal: ",",
  negate: false,
};

/** Choose which column is which in a bank's CSV file, then add it as a statement to check. */
export function CsvImport(props: { file: File; accountId: number; preview: CsvPreview; onClose: () => void; onDone: (draft: StatementDetail) => void }) {
  const { t } = useTranslation();
  const { preview } = props;
  const [map, setMap] = useState<CsvMapping>(preview.guess ?? { ...FALLBACK, delimiter: preview.delimiter as CsvMapping["delimiter"] });
  const [second, setSecond] = useState<number | null>(map.description[1] ?? null);
  const [opening, setOpening] = useState("");
  const [closing, setClosing] = useState("");
  const set = (change: Partial<CsvMapping>) => setMap((was) => ({ ...was, ...change }));
  const withBalances = map.balance !== null;
  const openingCents = opening.trim() ? parseEuros(opening) : null;
  const closingCents = closing.trim() ? parseEuros(closing) : null;
  const typedOk = (opening.trim() === "" || openingCents !== null) && (closing.trim() === "" || closingCents !== null);
  const needed = withBalances || (openingCents !== null && closingCents !== null);

  const columns = preview.columns;
  const choose = (value: number | null, change: (next: number | null) => void, label: string, optional = false) => (
    <Field label={label}>
      <select className="field" value={value ?? NONE} onChange={(e) => change(e.target.value === NONE ? null : Number(e.target.value))}>
        {optional && <option value={NONE}>{t("csv.none")}</option>}
        {columns.map((name, index) => (
          <option key={index} value={index}>
            {name}
          </option>
        ))}
      </select>
    </Field>
  );

  const send = useSave(() => {
    const form = new FormData();
    form.append("file", props.file);
    form.append("account_id", String(props.accountId));
    form.append("mapping", JSON.stringify({ ...map, description: second === null ? [map.description[0]] : [map.description[0], second] }));
    if (openingCents !== null) form.append("opening_cents", String(openingCents));
    if (closingCents !== null) form.append("closing_cents", String(closingCents));
    return api<StatementDetail>("/statements/csv", "POST", form);
  }, props.onDone);

  return (
    <Dialog title={t("csv.title")} onClose={props.onClose}>
      <Form className="space-y-4" onSubmit={() => send.mutate(undefined)}>
        <p className="text-soft">{t("csv.intro", { count: preview.row_count })}</p>
        {!preview.guess && <Notice tone="warn">{t("csv.noGuess")}</Notice>}
        <div className="overflow-x-auto rounded-lg border border-line">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="bg-page [&>th]:px-3 [&>th]:py-2">
                {columns.map((name, index) => (
                  <th key={index}>{name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {preview.rows.map((row, r) => (
                <tr key={r} className="border-t border-line [&>td]:px-3 [&>td]:py-1.5">
                  {columns.map((_, index) => (
                    <td key={index} className="whitespace-nowrap">
                      {row[index] ?? ""}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          {choose(map.date, (v) => set({ date: v ?? 0 }), t("csv.date"))}
          <Field label={t("csv.dateFormat")}>
            <select className="field" value={map.date_format} onChange={(e) => set({ date_format: e.target.value })}>
              {DATE_FORMATS.map((format) => (
                <option key={format} value={format}>
                  {format.replaceAll("%d", "dd").replaceAll("%m", "mm").replaceAll("%Y", "yyyy").replaceAll("%y", "yy")}
                </option>
              ))}
            </select>
          </Field>
          {choose(map.description[0] ?? 0, (v) => set({ description: [v ?? 0] }), t("csv.description"))}
          {choose(second, setSecond, t("csv.description2"), true)}
          <Field label={t("csv.amounts")}>
            <select className="field" value={map.amounts} onChange={(e) => set({ amounts: e.target.value as CsvMapping["amounts"] })}>
              <option value="amount">{t("csv.oneAmount")}</option>
              <option value="split">{t("csv.splitAmount")}</option>
            </select>
          </Field>
          <Field label={t("csv.decimal")}>
            <select className="field" value={map.decimal} onChange={(e) => set({ decimal: e.target.value as CsvMapping["decimal"] })}>
              <option value=",">{t("csv.comma")}</option>
              <option value=".">{t("csv.dot")}</option>
            </select>
          </Field>
          {map.amounts === "amount" ? (
            choose(map.amount, (v) => set({ amount: v }), t("csv.amount"))
          ) : (
            <>
              {choose(map.debit, (v) => set({ debit: v }), t("csv.debit"))}
              {choose(map.credit, (v) => set({ credit: v }), t("csv.credit"))}
            </>
          )}
          {choose(map.balance, (v) => set({ balance: v }), t("csv.balance"), true)}
        </div>
        {map.amounts === "amount" && <Check label={t("csv.negate")} checked={map.negate} onChange={(on) => set({ negate: on })} />}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("csv.opening")} hint={withBalances ? t("csv.optionalWithBalance") : t("csv.balanceHint")}>
            <input className="field num" inputMode="decimal" value={opening} onChange={(e) => setOpening(e.target.value)} />
          </Field>
          <Field label={t("csv.closing")} hint={withBalances ? t("csv.optionalWithBalance") : t("csv.balanceHint")}>
            <input className="field num" inputMode="decimal" value={closing} onChange={(e) => setClosing(e.target.value)} />
          </Field>
        </div>
        {!typedOk && <Notice tone="warn">{t("tx.amountBad")}</Notice>}
        <Problem error={send.error} />
        <DialogActions onCancel={props.onClose}>
          <button className="btn btn-main" disabled={send.isPending || !typedOk || !needed}>
            {t("csv.import")}
          </button>
        </DialogActions>
      </Form>
    </Dialog>
  );
}
