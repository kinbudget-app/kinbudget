import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useCategories } from "../../api/client";

/** A form whose submit runs `onSubmit` instead of reloading the page. */
export function Form({ onSubmit, className, children }: { onSubmit: () => void; className?: string; children: ReactNode }) {
  return (
    <form
      className={className}
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      {children}
    </form>
  );
}

/** A labelled control. The label wraps it, so clicking the label focuses the control. */
export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-sm text-soft">{hint}</span>}
    </label>
  );
}

/** A checkbox with its label and an optional hint underneath. */
export function Check(props: { label: string; hint?: string; checked: boolean; onChange: (on: boolean) => void }) {
  return (
    <label className="flex min-h-11 items-start gap-2.5 py-2.5 text-sm sm:min-h-9 sm:py-1.5">
      <input
        type="checkbox"
        className="mt-0.5 size-4.5 shrink-0 accent-accent"
        checked={props.checked}
        onChange={(event) => props.onChange(event.target.checked)}
      />
      <span>
        {props.label}
        {props.hint && <span className="block text-soft">{props.hint}</span>}
      </span>
    </label>
  );
}

/** Every category as select options, grouped under its parent. */
export function CategoryOptions({ spending = false }: { spending?: boolean }) {
  const categories = useCategories();
  return categories
    .filter((top) => top.parent_id === null && !(spending && top.is_income))
    .map((top) => (
      <optgroup key={top.id} label={top.name}>
        <option value={top.id}>{top.name}</option>
        {categories
          .filter((child) => child.parent_id === top.id)
          .map((child) => (
            <option key={child.id} value={child.id}>
              {child.name}
            </option>
          ))}
      </optgroup>
    ));
}

/** A select for a fixed list of values, with an empty choice on top. */
export function Choice<T extends string>(props: {
  label: string;
  value: T | "";
  options: readonly T[];
  names: "kind" | "status" | "method" | "account" | "matchType";
  empty?: string;
  onChange: (value: T | "") => void;
}) {
  const { t } = useTranslation();
  return (
    <Field label={props.label}>
      <select
        className="field"
        value={props.value}
        onChange={(event) => props.onChange(event.target.value as T | "")}
      >
        {props.empty !== undefined && <option value="">{props.empty}</option>}
        {props.options.map((option) => (
          <option key={option} value={option}>
            {t(`${props.names}.${option}` as string)}
          </option>
        ))}
      </select>
    </Field>
  );
}
