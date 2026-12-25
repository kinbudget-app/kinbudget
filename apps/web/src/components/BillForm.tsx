import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, useSave } from "../api/client";
import { UTILITIES, type Bill, type BillFields, type CustomUtility, type Unit, type Utility } from "../api/types";
import { centsToInput, parseEuros, parseQuantity, quantity } from "../format";
import { Check, Dialog, DialogActions, Field, Form, Problem } from "./ui";

interface Props {
  item: Bill | null; // null adds a new one
  /** A built-in utility, or null with `custom` set. */
  utility: Utility | null;
  custom: CustomUtility | null;
  provider: string; // the last one used, to save typing
  onClose: () => void;
  /** The utility the bill was saved for, which can differ from the one it opened with. */
  onSaved: (utility: Utility | null) => void;
}

/** What is particular to one utility. A combined invoice has two of these. */
interface Part {
  unit: Unit;
  used: string;
  total: string;
  energy: string;
  fixed: string;
  tax: string;
  estimated: boolean;
}

const money = (cents: number | null | undefined) => (cents == null ? "" : centsToInput(cents));
const unitOf = (utility: Utility | null, custom: CustomUtility | null): Unit =>
  custom?.unit ?? (utility === "water" ? "m3" : "kwh");

const part = (unit: Unit, item: Bill | null): Part => ({
  unit: item?.unit ?? unit,
  used: item ? quantity(item.consumption_milli).replaceAll(",", "") : "",
  total: money(item?.total_cents),
  energy: money(item?.energy_cents),
  fixed: money(item?.fixed_cents),
  tax: money(item?.tax_cents),
  estimated: item?.estimated ?? false,
});

/** The values to send, or null while something is missing or unclear. */
function values(utility: Utility | null, custom: CustomUtility | null, entry: Part) {
  const consumption = parseQuantity(entry.used);
  const total = parseEuros(entry.total);
  const parts = [entry.energy, entry.fixed, entry.tax].map((text) => (text ? parseEuros(text) : null));
  const unclear = [entry.energy, entry.fixed, entry.tax].some((text, i) => text && parts[i] === null);
  if (consumption === null || total === null || unclear) return null;
  const [energy_cents = null, fixed_cents = null, tax_cents = null] = parts;
  return {
    utility,
    custom_utility_id: custom?.id ?? null,
    unit: utility === "gas" ? entry.unit : unitOf(utility, custom),
    consumption_milli: consumption,
    total_cents: total,
    energy_cents,
    fixed_cents,
    tax_cents,
    estimated: entry.estimated,
  };
}

/** Add or edit a utility bill: period, consumption and cost, with the invoice PDF if there is one. */
export function BillForm({ item, utility: first, custom, provider: known, onClose, onSaved }: Props) {
  const { t } = useTranslation();
  const [utility, setUtility] = useState(item?.utility ?? first);
  const [provider, setProvider] = useState(item?.provider ?? known);
  const [start, setStart] = useState(item?.period_start ?? "");
  const [end, setEnd] = useState(item?.period_end ?? "");
  const [notes, setNotes] = useState(item?.notes ?? "");
  const [main, setMain] = useState(() => part(unitOf(first, custom), item));
  const [gas, setGas] = useState<Part | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [confirming, setConfirming] = useState(false);

  const combined = !item && utility === "electricity" && gas !== null;
  const entries = [values(utility, custom, main), ...(combined ? [values("gas", null, gas)] : [])];
  const shared = { provider, period_start: start, period_end: end, notes };
  const complete = entries.every((entry) => entry !== null);

  const save = useSave(
    async () => {
      const bills: BillFields[] = entries.flatMap((entry) => (entry ? [{ ...shared, ...entry }] : []));
      const form = new FormData();
      if (file) form.append("file", file);
      if (!item) {
        form.append("bills", JSON.stringify(bills));
        await api("/bills", "POST", form);
        return;
      }
      await api(`/bills/${item.id}`, "PUT", bills[0]);
      if (file) await api(`/bills/${item.id}/file`, "PUT", form);
    },
    () => onSaved(utility),
  );
  const remove = useSave(() => api(`/bills/${item?.id}`, "DELETE"), onClose);

  return (
    <Dialog title={t(item ? "bills.editTitle" : "bills.addTitle")} onClose={onClose}>
      <Form className="space-y-4" onSubmit={() => save.mutate(undefined)}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("bills.utility")}>
            {custom ? (
              <input className="field" readOnly value={custom.name} />
            ) : (
              <select
                className="field"
                value={utility ?? ""}
                onChange={(e) => {
                  const chosen = e.target.value as Utility;
                  setUtility(chosen);
                  setMain({ ...main, unit: unitOf(chosen, null) });
                }}
              >
                {UTILITIES.map((u) => (
                  <option key={u} value={u}>
                    {t(`utility.${u}`)}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label={t("bills.provider")}>
            <input className="field" required maxLength={100} value={provider} onChange={(e) => setProvider(e.target.value)} />
          </Field>
          <Field label={t("bills.start")}>
            <input className="field" type="date" required value={start} onChange={(e) => setStart(e.target.value)} />
          </Field>
          <Field label={t("bills.end")}>
            <input className="field" type="date" required min={start} value={end} onChange={(e) => setEnd(e.target.value)} />
          </Field>
        </div>

        <PartFields utility={utility} custom={custom} entry={main} onChange={setMain} />
        {!item && utility === "electricity" && (
          <Check label={t("bills.alsoGas")} checked={gas !== null} onChange={(on) => setGas(on ? part("kwh", null) : null)} />
        )}
        {combined && (
          <fieldset className="space-y-4 rounded-lg border border-line p-3">
            <legend className="px-1 text-sm font-semibold">{t("utility.gas")}</legend>
            <PartFields utility="gas" custom={null} entry={gas} onChange={setGas} />
          </fieldset>
        )}

        <Field label={t(item?.has_file ? "bills.replaceFile" : "bills.file")}>
          <input className="field py-2" type="file" accept="application/pdf,.pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </Field>
        <Field label={t("tx.notes")}>
          <textarea className="field py-2" rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        <Problem error={save.error ?? remove.error} />
        <DialogActions
          onCancel={onClose}
          danger={
            item && (
              <button
                type="button"
                className="btn btn-bad"
                disabled={remove.isPending}
                onClick={() => (confirming ? remove.mutate(undefined) : setConfirming(true))}
              >
                {t(confirming ? "bills.deleteYes" : "common.delete")}
              </button>
            )
          }
        >
          <button className="btn btn-main" disabled={save.isPending || !complete}>
            {t("common.save")}
          </button>
        </DialogActions>
      </Form>
    </Dialog>
  );
}

function PartFields(props: { utility: Utility | null; custom: CustomUtility | null; entry: Part; onChange: (entry: Part) => void }) {
  const { utility, custom, entry, onChange } = props;
  const { t } = useTranslation();
  const set = (changes: Partial<Part>) => onChange({ ...entry, ...changes });
  const unit = utility === "gas" ? entry.unit : unitOf(utility, custom);
  const amount = (label: "total" | "energy" | "fixed" | "tax") => (
    <Field label={t(`bills.${label}`)}>
      <input
        className="field num"
        inputMode="decimal"
        required={label === "total"}
        value={entry[label]}
        onChange={(e) => set({ [label]: e.target.value })}
      />
    </Field>
  );
  return (
    <div className="space-y-3">
      <div className="grid gap-4 sm:grid-cols-2">
        {utility === "gas" && (
          <Field label={t("bills.gasUnit")}>
            <select className="field" value={entry.unit} onChange={(e) => set({ unit: e.target.value as Unit })}>
              <option value="kwh">{t("unit.kwh")}</option>
              <option value="m3">{t("unit.m3")}</option>
            </select>
          </Field>
        )}
        <Field
          label={t("bills.consumption", { unit: t(`unit.${unit}`) })}
          hint={entry.used && parseQuantity(entry.used) === null ? t("bills.consumptionBad") : undefined}
        >
          <input className="field num" inputMode="decimal" required value={entry.used} onChange={(e) => set({ used: e.target.value })} />
        </Field>
        {amount("total")}
      </div>
      <details open={Boolean(entry.energy || entry.fixed || entry.tax)}>
        <summary className="min-h-9 py-2 text-sm text-soft">{t("bills.parts")}</summary>
        <div className="grid gap-4 sm:grid-cols-3">
          {amount("energy")}
          {amount("fixed")}
          {amount("tax")}
        </div>
        <p className="mt-1 text-sm text-soft">{t("bills.partsHint")}</p>
      </details>
      <Check label={t("bills.estimated")} checked={entry.estimated} onChange={(estimated) => set({ estimated })} />
    </div>
  );
}
