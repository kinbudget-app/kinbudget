import { useMutation } from "@tanstack/react-query";
import { useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import { api, queryClient } from "../api/client";
import { Field, Form, Problem } from "../components/ui";

const POINTS = ["private", "reconciled", "utilities"] as const;
/** Bar heights for the brand art: a roof over the household's budget, rising once on load. */
const BARS = [70, 112, 88, 150, 124];

/** The sign-in screen: a brand panel and the form. Shown whenever the session has ended. */
export function Login() {
  const { t } = useTranslation();
  const [username, setUsername] = useState("family");
  const [password, setPassword] = useState("");
  const [shown, setShown] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  // Refresh only on success: checking who is signed in replaces this form, and its error with it.
  const login = useMutation({
    mutationFn: () => api("/auth/login", "POST", { username, password }),
    onSuccess: () => queryClient.invalidateQueries(),
  });
  return (
    <main className="grid min-h-dvh grid-rows-[auto_1fr] lg:grid-cols-[5fr_4fr] lg:grid-rows-1">
      <aside className="login-brand relative flex flex-col justify-between gap-10 overflow-hidden px-6 py-5 text-white lg:px-14 lg:py-12">
        <p className="relative flex items-center gap-2.5 text-lg font-semibold">
          <img src="/icon.svg" alt="" className="size-8 rounded-lg ring-1 ring-white/25" /> {t("app")}
        </p>
        <div className="relative hidden max-w-lg space-y-8 lg:block">
          <div className="space-y-3">
            <p className="text-4xl leading-tight font-semibold tracking-tight text-balance">{t("login.tagline")}</p>
            <p className="text-lg text-white/80 text-pretty">{t("login.lead")}</p>
          </div>
          <ul className="space-y-3 text-white/90">
            {POINTS.map((point) => (
              <li key={point} className="flex items-start gap-3">
                <svg viewBox="0 0 24 24" className="mt-0.5 size-5 shrink-0 text-white/70" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d="m5 12.5 4.5 4.5L19 7.5" />
                </svg>
                {t(`login.points.${point}`)}
              </li>
            ))}
          </ul>
        </div>
        <svg viewBox="0 0 400 320" className="pointer-events-none absolute top-[9%] right-6 hidden w-[420px] max-w-none lg:block" fill="none" aria-hidden>
          <path className="login-roof" pathLength="1" d="M30 160 200 34l170 126" stroke="white" strokeOpacity="0.3" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          {BARS.map((height, i) => (
            <rect key={i} className="login-bar" style={{ "--i": i } as CSSProperties} x={94 + i * 46} y={290 - height} width="28" height={height} rx="6" fill="white" fillOpacity={i === 3 ? 0.26 : 0.13} />
          ))}
        </svg>
      </aside>
      <div className="flex items-center justify-center px-4 py-10 sm:px-8">
        <Form className="w-full max-w-sm space-y-5" onSubmit={() => login.mutate()}>
          <div className="space-y-1.5">
            <h1>{t("login.title")}</h1>
            <p className="text-soft">{t("login.subtitle")}</p>
          </div>
          <Field label={t("login.username")}>
            <input className="field" autoComplete="username" autoCapitalize="none" spellCheck={false} required value={username} onChange={(e) => setUsername(e.target.value)} />
          </Field>
          <Field label={t("login.password")}>
            <span className="relative block">
              <input
                className="field pr-16"
                type={shown ? "text" : "password"}
                autoComplete="current-password"
                autoFocus
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                onKeyUp={(e) => setCapsLock(e.getModifierState("CapsLock"))}
                onBlur={() => setCapsLock(false)}
              />
              <button
                type="button"
                className="absolute inset-y-0 right-0 min-w-14 rounded-r-lg px-3 text-sm font-medium text-accent hover:bg-tint"
                aria-pressed={shown}
                onClick={() => setShown(!shown)}
              >
                {shown ? t("login.hide") : t("login.show")}
              </button>
            </span>
          </Field>
          {capsLock && <p className="-mt-2 text-sm text-warn">{t("login.capsLock")}</p>}
          <Problem error={login.error} />
          <button className="btn btn-main w-full" disabled={login.isPending}>
            {login.isPending ? t("login.pending") : t("login.submit")}
          </button>
          <p className="text-center text-sm text-soft">{t("login.footer")}</p>
        </Form>
      </div>
    </main>
  );
}
