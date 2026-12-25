import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, useGet, useSave } from "../api/client";
import { KINDS, MATCH_TYPES, PAYMENT_METHODS, type Rule, type RulePreview } from "../api/types";
import { CategoryOptions, Choice, Dialog, DialogActions, Field, Form, Problem } from "./ui";

export type RuleDraft = Omit<Rule, "id" | "merchant"> & { id?: number; merchant: string };

export const emptyRule: RuleDraft = {
  priority: 100,
  match_type: "contains",
  pattern: "",
  kind: null,
  payment_method: null,
  merchant: "",
  category_id: null,
};

/** Add or edit a rule, with a live count of the imported rows it would match. */
export function RuleForm({ start, onClose }: { start: RuleDraft; onClose: () => void }) {
  const { t } = useTranslation();
  const [rule, setRule] = useState(start);
  const set = (changes: Partial<RuleDraft>) => setRule((old) => ({ ...old, ...changes }));
  const { id, ...body } = rule;
  const save = useSave(() => api(id ? `/rules/${id}` : "/rules", id ? "PUT" : "POST", body), onClose);
  const complete = Boolean(
    rule.pattern.trim() && (rule.kind || rule.payment_method || rule.merchant.trim() || rule.category_id),
  );
  return (
    <Dialog title={t(id ? "cat.editRule" : "cat.addRule")} onClose={onClose}>
      <Form className="space-y-4" onSubmit={() => save.mutate(undefined)}>
        <div className="grid gap-4 sm:grid-cols-[10rem_1fr]">
          <Choice
            label={t("cat.when")}
            names="matchType"
            options={MATCH_TYPES}
            value={rule.match_type}
            onChange={(value) => value && set({ match_type: value })}
          />
          <Field label={t("cat.pattern")}>
            <input className="field" required maxLength={300} value={rule.pattern} onChange={(e) => set({ pattern: e.target.value })} />
          </Field>
        </div>
        <Preview matchType={rule.match_type} pattern={rule.pattern} />
        <fieldset className="grid gap-4 border-t border-line pt-4 sm:grid-cols-2">
          <legend className="sr-only">{t("cat.then")}</legend>
          <Field label={t("tx.category")}>
            <select className="field" value={rule.category_id ?? ""} onChange={(e) => set({ category_id: Number(e.target.value) || null })}>
              <option value="">{t("cat.keep")}</option>
              <CategoryOptions />
            </select>
          </Field>
          <Field label={t("tx.merchant")}>
            <input className="field" maxLength={200} value={rule.merchant} onChange={(e) => set({ merchant: e.target.value })} />
          </Field>
          <Choice label={t("tx.kind")} names="kind" options={KINDS} empty={t("cat.keep")} value={rule.kind ?? ""} onChange={(v) => set({ kind: v || null })} />
          <Choice
            label={t("tx.method")}
            names="method"
            options={PAYMENT_METHODS}
            empty={t("cat.keep")}
            value={rule.payment_method ?? ""}
            onChange={(v) => set({ payment_method: v || null })}
          />
          <Field label={t("cat.priority")} hint={t("cat.priorityHint")}>
            <input className="field" type="number" min={1} max={1000} required value={rule.priority} onChange={(e) => set({ priority: Number(e.target.value) })} />
          </Field>
        </fieldset>
        <Problem error={save.error} />
        <DialogActions onCancel={onClose}>
          <button className="btn btn-main" disabled={!complete || save.isPending}>
            {t("common.save")}
          </button>
        </DialogActions>
      </Form>
    </Dialog>
  );
}

function Preview({ matchType, pattern }: { matchType: string; pattern: string }) {
  const { t } = useTranslation();
  const [result, setResult] = useState<RulePreview | null>(null);
  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => {
      if (!pattern.trim()) return setResult(null);
      // "kind" only satisfies the API's check that a rule does something. Nothing is saved.
      api<RulePreview>("/rules/preview", "POST", { match_type: matchType, pattern, kind: "expense" }).then(
        (found) => current && setResult(found),
        () => current && setResult(null),
      );
    }, 300);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [matchType, pattern]);
  if (!result) return null;
  return (
    <div className="rounded-lg bg-tint px-4 py-3 text-sm" role="status">
      <p className="font-medium">
        {t("cat.preview", { count: result.matching })} {result.confirmed > 0 && t("cat.protected", { count: result.confirmed })}
      </p>
      <ul className="mt-1 text-soft">
        {result.examples.slice(0, 4).map((example) => (
          <li key={example} className="truncate">
            {example}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Starts a rule from a transaction the user has just classified. */
export function RuleFromTransaction(props: { id: number; draft: Partial<RuleDraft>; onClose: () => void }) {
  const suggestion = useGet<{ pattern: string }>(`/rules/suggestion?transaction_id=${props.id}`);
  if (!suggestion.data) return null;
  return <RuleForm start={{ ...emptyRule, ...props.draft, pattern: suggestion.data.pattern }} onClose={props.onClose} />;
}
