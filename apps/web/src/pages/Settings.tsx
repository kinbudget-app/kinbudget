import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, useAccounts, useGet, useSave } from "../api/client";
import type { Account, Member, MailStatus, MoneySettings, SyncSettings } from "../api/types";
import { ConfirmDialog, Field, Form, Notice, PageHeader, Problem } from "../components/ui";
import { centsToInput, dateTime, moneyExample, parseEuros } from "../format";
import { setTheme, THEMES, useTheme } from "../theme";

/** Household settings (accounts, people, starting cash, email) and personal ones (theme, password). */
export function Settings() {
  const { t } = useTranslation();
  const cash = useAccounts().find((a) => a.type === "cash");
  const status = useGet<MailStatus>("/mail").data;
  const mail = status?.enabled ? status : undefined;
  return (
    <div className="max-w-xl space-y-8">
      <PageHeader title={t("nav.settings")} />
      <BankAccounts />
      <Money />
      <Members />
      {cash && <CashForm key={cash.opening_cents} cents={cash.opening_cents} />}
      {mail && (
        <section className="card space-y-2 p-5">
          <h2>{t("settings.mail")}</h2>
          <p className="text-soft">
            {!mail.configured
              ? t("docs.notConfigured")
              : mail.succeeded_at
                ? t("docs.lastCheck", { when: dateTime(mail.succeeded_at) })
                : t("docs.never")}
          </p>
          {mail.source && <p className="text-sm text-soft">{t(`settings.source_${mail.source}`)}</p>}
          {mail.error && <Notice tone="warn">{mail.error}</Notice>}
          <SyncInterval />
        </section>
      )}
      <section className="card space-y-6 p-5">
        <h2>{t("settings.personal")}</h2>
        <ThemePicker />
        <PasswordForm />
      </section>
    </div>
  );
}

/** The household's currency and how numbers are written. Amounts are relabelled, never converted. */
function Money() {
  const current = useGet<MoneySettings>("/settings/money").data;
  if (!current) return null;
  return <MoneyForm key={`${current.currency}-${current.number_locale}`} current={current} />;
}

function MoneyForm({ current }: { current: MoneySettings }) {
  const { t } = useTranslation();
  const [currency, setCurrency] = useState(current.currency);
  const [locale, setLocale] = useState(current.number_locale);
  const save = useSave(() => api<MoneySettings>("/settings/money", "PUT", { currency, number_locale: locale }));
  const changed = currency !== current.currency || locale !== current.number_locale;
  const relabels = currency !== current.currency && current.has_transactions;
  const names = new Intl.DisplayNames(["en"], { type: "currency" });
  return (
    <section className="card space-y-3 p-5">
      <h2>{t("settings.money")}</h2>
      <p className="text-sm text-soft">{t("settings.moneyHint")}</p>
      <Form className="space-y-3" onSubmit={() => save.mutate(undefined)}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("settings.currency")}>
            <select className="field" value={currency} onChange={(e) => setCurrency(e.target.value)}>
              {current.currencies.map((code) => (
                <option key={code} value={code}>
                  {code} · {names.of(code)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("settings.numberFormat")}>
            <select className="field" value={locale} onChange={(e) => setLocale(e.target.value)}>
              {current.number_locales.map((code) => (
                <option key={code} value={code}>
                  {moneyExample(currency, code)}
                </option>
              ))}
            </select>
          </Field>
        </div>
        {relabels && <Notice tone="warn">{t("settings.currencyRelabels", { from: current.currency, to: currency })}</Notice>}
        <Problem error={save.error} />
        <button className="btn btn-main" disabled={!changed || save.isPending}>
          {t("common.save")}
        </button>
      </Form>
    </section>
  );
}

function BankAccounts() {
  const { t } = useTranslation();
  const banks = useAccounts().filter((a) => a.type !== "cash");
  const [name, setName] = useState("");
  const [type, setType] = useState<"bank" | "credit">("bank");
  const [editing, setEditing] = useState<{ id: number; name: string } | null>(null);
  const add = useSave(() => api("/accounts", "POST", { name, type }), () => setName(""));
  const rename = useSave(() => api(`/accounts/${editing?.id}`, "PUT", { name: editing?.name }), () => setEditing(null));
  const [deleting, setDeleting] = useState<Account | null>(null);
  const remove = useSave(
    () => api(`/accounts/${deleting?.id}`, "DELETE"),
    () => setDeleting(null),
  );
  return (
    <section className="card space-y-3 p-5">
      <h2>{t("settings.banks")}</h2>
      <p className="text-soft">{t("settings.banksNote")}</p>
      <ul className="divide-y divide-line rounded-xl border border-line bg-card">
        {banks.map((bank) => (
          <li key={bank.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
            {editing?.id === bank.id ? (
              <Form className="flex flex-1 gap-2" onSubmit={() => rename.mutate(undefined)}>
                <input className="field" aria-label={t("settings.bankName")} required maxLength={100} value={editing.name} onChange={(e) => setEditing({ id: bank.id, name: e.target.value })} />
                <button className="btn btn-main" disabled={rename.isPending}>
                  {t("common.save")}
                </button>
                <button type="button" className="btn" onClick={() => setEditing(null)}>
                  {t("common.cancel")}
                </button>
              </Form>
            ) : (
              <>
                <span className="font-medium">
                  {bank.name}
                  {bank.type === "credit" && <span className="ml-2 text-sm font-normal text-soft">{t("account.credit")}</span>}
                </span>
                <span className="flex gap-2">
                  <button className="btn" onClick={() => setEditing({ id: bank.id, name: bank.name })}>
                    {t("common.edit")}
                  </button>
                  {(bank.type === "credit" || banks.filter((a) => a.type === "bank").length > 1) && (
                    <button className="btn btn-bad" onClick={() => setDeleting(bank)}>
                      {t("common.delete")}
                    </button>
                  )}
                </span>
              </>
            )}
          </li>
        ))}
      </ul>
      <Form className="flex gap-2" onSubmit={() => add.mutate(undefined)}>
        <select className="field w-auto" aria-label={t("settings.accountType")} value={type} onChange={(e) => setType(e.target.value as "bank" | "credit")}>
          <option value="bank">{t("account.bank")}</option>
          <option value="credit">{t("account.credit")}</option>
        </select>
        <input className="field" aria-label={t("settings.bankName")} placeholder={t("settings.bankName")} required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
        <button className="btn btn-main" disabled={add.isPending}>
          {t("settings.addBank")}
        </button>
      </Form>
      <Problem error={add.error ?? rename.error} />
      {deleting && (
        <ConfirmDialog
          title={t("settings.deleteAccount")}
          action={t("settings.deleteAccount")}
          pending={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(undefined)}
          onClose={() => setDeleting(null)}
        >
          <p>{t("settings.confirmDeleteAccount", { name: deleting.name })}</p>
        </ConfirmDialog>
      )}
    </section>
  );
}

function Members() {
  const { t } = useTranslation();
  const members = useGet<Member[]>("/users").data ?? [];
  const me = useGet<{ id: number }>("/auth/me").data?.id;
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [resetting, setResetting] = useState<{ id: number; password: string } | null>(null);
  const [removing, setRemoving] = useState<Member | null>(null);
  const add = useSave(
    () => api("/users", "POST", { username: username.trim(), password }),
    () => {
      setUsername("");
      setPassword("");
    },
  );
  const reset = useSave(
    () => api(`/users/${resetting?.id}/password`, "POST", { new: resetting?.password }),
    () => setResetting(null),
  );
  const remove = useSave(
    () => api(`/users/${removing?.id}`, "DELETE"),
    () => setRemoving(null),
  );
  return (
    <section className="card space-y-3 p-5">
      <h2>{t("settings.members")}</h2>
      <p className="text-soft">{t("settings.membersNote")}</p>
      <ul className="divide-y divide-line rounded-xl border border-line bg-card">
        {members.map((member) => (
          <li key={member.id} className="space-y-2 px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-medium">
                {member.username}
                {member.id === me && <span className="ml-2 text-sm font-normal text-soft">{t("settings.you")}</span>}
              </span>
              {member.id !== me && (
                <span className="flex gap-2">
                  <button className="btn" onClick={() => setResetting({ id: member.id, password: "" })}>
                    {t("settings.resetPassword")}
                  </button>
                  <button className="btn" onClick={() => setRemoving(member)}>
                    {t("settings.removeMember")}
                  </button>
                </span>
              )}
            </div>
            {resetting?.id === member.id && (
              <Form className="flex flex-wrap gap-2" onSubmit={() => reset.mutate(undefined)}>
                <input
                  className="field flex-1"
                  type="password"
                  autoComplete="new-password"
                  aria-label={t("settings.newPasswordFor", { name: member.username })}
                  placeholder={t("settings.newPasswordFor", { name: member.username })}
                  minLength={8}
                  required
                  value={resetting.password}
                  onChange={(e) => setResetting({ id: member.id, password: e.target.value })}
                />
                <button className="btn btn-main" disabled={reset.isPending}>
                  {t("common.save")}
                </button>
                <button type="button" className="btn" onClick={() => setResetting(null)}>
                  {t("common.cancel")}
                </button>
              </Form>
            )}
          </li>
        ))}
      </ul>
      <Problem error={reset.error} />
      <Form className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]" onSubmit={() => add.mutate(undefined)}>
        <input
          className="field"
          aria-label={t("settings.memberName")}
          placeholder={t("settings.memberName")}
          required
          minLength={3}
          maxLength={50}
          pattern="[A-Za-z0-9._\-]+"
          autoCapitalize="none"
          spellCheck={false}
          value={username}
          onChange={(e) => setUsername(e.target.value)}
        />
        <input
          className="field"
          type="password"
          autoComplete="new-password"
          aria-label={t("settings.memberPassword")}
          placeholder={t("settings.memberPassword")}
          minLength={8}
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <button className="btn btn-main" disabled={add.isPending}>
          {t("settings.addMember")}
        </button>
      </Form>
      <p className="text-sm text-soft">{t("settings.memberHint")}</p>
      <Problem error={add.error} />
      {removing && (
        <ConfirmDialog
          title={t("settings.removeMember")}
          action={t("settings.removeMember")}
          pending={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(undefined)}
          onClose={() => setRemoving(null)}
        >
          <p>{t("settings.confirmRemoveMember", { name: removing.username })}</p>
        </ConfirmDialog>
      )}
    </section>
  );
}

function CashForm({ cents }: { cents: number }) {
  const { t } = useTranslation();
  const [text, setText] = useState(centsToInput(cents));
  const value = parseEuros(text);
  const save = useSave(() => api("/accounts/cash", "PATCH", { opening_cents: value }));
  return (
    <Form className="card space-y-3 p-5" onSubmit={() => save.mutate(undefined)}>
      <h2>{t("settings.cash")}</h2>
      <Field label={t("common.amount")} hint={value === null ? t("tx.amountBad") : t("settings.cashNote")}>
        <input className="field num" inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} />
      </Field>
      <Problem error={save.error} />
      <button className="btn btn-main" disabled={value === null || value < 0 || save.isPending}>
        {t("common.save")}
      </button>
    </Form>
  );
}

function PasswordForm() {
  const { t } = useTranslation();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const mismatch = again !== "" && again !== next;
  const save = useSave(
    () => api("/auth/password", "POST", { current, new: next }),
    () => {
      setCurrent("");
      setNext("");
      setAgain("");
    },
  );
  return (
    <Form className="space-y-3" onSubmit={() => save.mutate(undefined)}>
      <h3 className="font-medium">{t("settings.password")}</h3>
      <Field label={t("settings.currentPassword")}>
        <input className="field" type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
      </Field>
      <Field label={t("settings.newPassword")} hint={t("settings.newPasswordHint")}>
        <input className="field" type="password" autoComplete="new-password" minLength={8} required value={next} onChange={(e) => setNext(e.target.value)} />
      </Field>
      <Field label={t("settings.repeatPassword")} hint={mismatch ? t("settings.passwordsDiffer") : undefined}>
        <input className="field" type="password" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} />
      </Field>
      <Problem error={save.error} />
      {save.isSuccess && <Notice>{t("settings.passwordChanged")}</Notice>}
      <button className="btn btn-main" disabled={!current || next.length < 8 || next !== again || save.isPending}>
        {t("settings.changePassword")}
      </button>
    </Form>
  );
}

function ThemePicker() {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <fieldset className="space-y-3">
      <legend className="font-medium">{t("settings.appearance")}</legend>
      <div className="flex flex-wrap gap-2">
        {THEMES.map((value) => (
          <label
            key={value}
            className="btn has-checked:border-accent has-checked:bg-tint has-checked:text-accent has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-accent"
          >
            <input
              type="radio"
              name="theme"
              className="sr-only"
              checked={theme === value}
              onChange={() => setTheme(value)}
            />
            {t(`settings.theme.${value}`)}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

const INTERVALS = [15, 30, 60, 120, 240, 360, 720, 1440];

function SyncInterval() {
  const { t } = useTranslation();
  const current = useGet<SyncSettings>("/settings/sync").data;
  const save = useSave((minutes: number) => api<SyncSettings>("/settings/sync", "PUT", { interval_minutes: minutes }));
  if (!current) return null;
  const label = (minutes: number) =>
    minutes % 60 === 0 ? t("settings.syncHours", { count: minutes / 60 }) : t("settings.syncMinutes", { count: minutes });
  // A value set some other way still shows, even if it is not one of the usual choices.
  const choices = [...new Set([...INTERVALS, current.interval_minutes, current.default_minutes])].sort((a, b) => a - b);
  return (
    <div className="space-y-2 pt-2">
      <Field label={t("settings.syncEvery")} hint={t("settings.syncHint")}>
        <select
          className="field"
          value={current.interval_minutes}
          disabled={save.isPending}
          onChange={(event) => save.mutate(Number(event.target.value))}
        >
          {choices.map((minutes) => (
            <option key={minutes} value={minutes}>
              {minutes === current.default_minutes ? t("settings.syncDefault", { label: label(minutes) }) : label(minutes)}
            </option>
          ))}
        </select>
      </Field>
      <Problem error={save.error} />
      {save.isSuccess && <p className="text-sm text-soft">{t("settings.saved")}</p>}
    </div>
  );
}
