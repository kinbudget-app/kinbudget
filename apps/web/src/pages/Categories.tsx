import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, useCategories, useGet, useSave } from "../api/client";
import type { Category, Rule } from "../api/types";
import { emptyRule, RuleForm, type RuleDraft } from "../components/RuleForm";
import { Check, ConfirmDialog, Dialog, DialogActions, Field, Form, PageHeader, Problem, Tag } from "../components/ui";

type CategoryDraft = Omit<Category, "id"> & { id?: number };

/** Categories (two levels) and the rules that fill them in on imported transactions. */
export function Categories() {
  const { t } = useTranslation();
  const categories = useCategories();
  const rules = useGet<Rule[]>("/rules").data ?? [];
  const [category, setCategory] = useState<CategoryDraft | null>(null);
  const [rule, setRule] = useState<RuleDraft | null>(null);
  const [deletingRule, setDeletingRule] = useState<Rule | null>(null);
  const removeRule = useSave(
    () => api(`/rules/${deletingRule?.id}`, "DELETE"),
    () => setDeletingRule(null),
  );
  const name = (id: number | null) => categories.find((c) => c.id === id)?.name;

  return (
    <div className="space-y-8">
      <PageHeader title={t("nav.categories")} />
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h2>{t("cat.title")}</h2>
          <button className="btn" onClick={() => setCategory({ name: "", parent_id: null, non_discretionary: false, is_income: false })}>
            {t("cat.add")}
          </button>
        </div>
        <ul className="card divide-y divide-line">
          {categories
            .filter((top) => top.parent_id === null)
            .map((top) => (
              <li key={top.id} className="px-4 py-3 sm:grid sm:grid-cols-[12rem_1fr] sm:gap-4">
                <button className="flex min-h-9 items-center gap-2 font-medium hover:underline" onClick={() => setCategory(top)}>
                  {top.name} {top.is_income ? <Tag tone="info">{t("cat.income")}</Tag> : top.non_discretionary && <Tag tone="info">{t("cat.nonDiscretionary")}</Tag>}
                </button>
                <span className="flex flex-wrap gap-x-4">
                  {categories
                    .filter((child) => child.parent_id === top.id)
                    .map((child) => (
                      <button key={child.id} className="min-h-9 text-sm text-soft hover:text-ink hover:underline" onClick={() => setCategory(child)}>
                        {child.name}
                      </button>
                    ))}
                </span>
              </li>
            ))}
        </ul>
      </section>

      <section className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h2>{t("cat.rules")}</h2>
          <button className="btn" onClick={() => setRule(emptyRule)}>
            {t("cat.addRule")}
          </button>
        </div>
        <p className="text-sm text-soft">{t("cat.rulesNote")}</p>
        <ul className="card divide-y divide-line">
          {rules.map((item) => (
            <li key={item.id} className="flex items-center gap-3 px-4 py-2 text-sm">
              <button className="min-w-0 flex-1 py-1 text-left" onClick={() => setRule({ ...item, merchant: item.merchant ?? "" })}>
                <span className="block truncate">
                  <span className="text-soft">{t(`matchType.${item.match_type}`)}</span> <strong className="font-medium">{item.pattern}</strong>
                </span>
                <span className="block truncate text-soft">
                  {[
                    item.kind && t(`kind.${item.kind}`),
                    name(item.category_id),
                    item.merchant,
                    item.payment_method && t(`method.${item.payment_method}`),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </button>
              <button
                className="btn btn-bad border-transparent px-3"
                aria-label={`${t("common.delete")}: ${item.pattern}`}
                onClick={() => setDeletingRule(item)}
              >
                {t("common.delete")}
              </button>
            </li>
          ))}
        </ul>
      </section>
      {category && <CategoryForm start={category} onClose={() => setCategory(null)} />}
      {rule && <RuleForm start={rule} onClose={() => setRule(null)} />}
      {deletingRule && (
        <ConfirmDialog
          title={t("cat.deleteRule")}
          action={t("cat.deleteRule")}
          pending={removeRule.isPending}
          error={removeRule.error}
          onConfirm={() => removeRule.mutate(undefined)}
          onClose={() => setDeletingRule(null)}
        >
          <p>{t("cat.confirmDeleteRule", { pattern: deletingRule.pattern })}</p>
        </ConfirmDialog>
      )}
    </div>
  );
}

function CategoryForm({ start, onClose }: { start: CategoryDraft; onClose: () => void }) {
  const { t } = useTranslation();
  const categories = useCategories();
  const [draft, setDraft] = useState(start);
  const { id, ...body } = draft;
  const save = useSave(() => api(id ? `/categories/${id}` : "/categories", id ? "PUT" : "POST", body), onClose);
  const [confirming, setConfirming] = useState(false);
  const remove = useSave(() => api(`/categories/${id}`, "DELETE"), onClose);
  return (
    <Dialog title={t(id ? "cat.editTitle" : "cat.add")} onClose={onClose}>
      <Form className="space-y-4" onSubmit={() => save.mutate(undefined)}>
        <Field label={t("cat.name")}>
          <input className="field" required maxLength={100} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        </Field>
        <Field label={t("cat.parent")}>
          <select className="field" value={draft.parent_id ?? ""} onChange={(e) => setDraft({ ...draft, parent_id: Number(e.target.value) || null })}>
            <option value="">{t("cat.top")}</option>
            {categories
              .filter((c) => c.parent_id === null && c.id !== id)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
          </select>
        </Field>
        {draft.parent_id === null && (
          <Check
            label={t("cat.income")}
            hint={t("cat.incomeHint")}
            checked={draft.is_income}
            onChange={(is_income) => setDraft({ ...draft, is_income, non_discretionary: is_income ? false : draft.non_discretionary })}
          />
        )}
        {!draft.is_income && (
          <Check
            label={t("cat.nonDiscretionary")}
            hint={t("cat.nonDiscretionaryHint")}
            checked={draft.non_discretionary}
            onChange={(non_discretionary) => setDraft({ ...draft, non_discretionary })}
          />
        )}
        <Problem error={save.error ?? remove.error} />
        <DialogActions
          onCancel={onClose}
          danger={
            id && (
              <button type="button" className="btn btn-bad" disabled={remove.isPending} onClick={() => (confirming ? remove.mutate(undefined) : setConfirming(true))}>
                {t(confirming ? "cat.deleteYes" : "common.delete")}
              </button>
            )
          }
        >
          <button className="btn btn-main" disabled={save.isPending}>
            {t("common.save")}
          </button>
        </DialogActions>
      </Form>
    </Dialog>
  );
}
