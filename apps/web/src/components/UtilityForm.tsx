import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, useSave } from "../api/client";
import { UNITS, type CustomUtility, type Unit } from "../api/types";
import { CategoryOptions, Dialog, DialogActions, Field, Form, Problem } from "./ui";

interface Props {
  item: CustomUtility | null; // null adds a new one
  onClose: () => void;
  onSaved: (saved: CustomUtility) => void;
  onDeleted: () => void;
}

/** Add or edit a utility of the household's own, such as heating oil or waste collection. */
export function UtilityForm({ item, onClose, onSaved, onDeleted }: Props) {
  const { t } = useTranslation();
  const [name, setName] = useState(item?.name ?? "");
  // null makes a new category with the utility's name, inside Utilities.
  const [category, setCategory] = useState<number | null>(item?.category_id ?? null);
  const [unit, setUnit] = useState<Unit | null>(item?.unit ?? null);
  const [confirming, setConfirming] = useState(false);
  const billed = (item?.bills ?? 0) > 0;

  const save = useSave(() => {
    const body = { name, category_id: category, unit };
    return api<CustomUtility>(item ? `/utilities/${item.id}` : "/utilities", item ? "PUT" : "POST", body);
  }, onSaved);
  const remove = useSave(() => api(`/utilities/${item?.id}`, "DELETE"), onDeleted);

  return (
    <Dialog title={t(item ? "utilities.editTitle" : "utilities.addTitle")} onClose={onClose}>
      <Form className="space-y-4" onSubmit={() => save.mutate(undefined)}>
        <Field label={t("utilities.name")}>
          <input
            className="field"
            required
            maxLength={50}
            placeholder={t("utilities.namePlaceholder")}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>
        <Field label={t("utilities.category")} hint={t("utilities.categoryHint")}>
          <select className="field" value={category ?? ""} onChange={(e) => setCategory(Number(e.target.value) || null)}>
            {!item && <option value="">{t("utilities.newCategory")}</option>}
            <CategoryOptions spending />
          </select>
        </Field>
        <Field label={t("utilities.unit")} hint={t(billed ? "utilities.unitLocked" : "utilities.unitHint")}>
          <select
            className="field"
            disabled={billed}
            value={unit ?? ""}
            onChange={(e) => setUnit((e.target.value || null) as Unit | null)}
          >
            <option value="">{t("utilities.noUnit")}</option>
            {UNITS.map((u) => (
              <option key={u} value={u}>
                {t(`unit.${u}`)}
              </option>
            ))}
          </select>
        </Field>
        <Problem error={save.error ?? remove.error} />
        <DialogActions
          onCancel={onClose}
          danger={
            item && (
              <button
                type="button"
                className="btn btn-bad"
                disabled={remove.isPending || billed}
                title={billed ? t("utilities.deleteBillsFirst") : undefined}
                onClick={() => (confirming ? remove.mutate(undefined) : setConfirming(true))}
              >
                {t(confirming ? "utilities.deleteYes" : "common.delete")}
              </button>
            )
          }
        >
          <button className="btn btn-main" disabled={save.isPending || !name.trim()}>
            {t("common.save")}
          </button>
        </DialogActions>
      </Form>
    </Dialog>
  );
}
