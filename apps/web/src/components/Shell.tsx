import { Fragment } from "react";
import { useTranslation } from "react-i18next";
import { NavLink, Outlet, useLocation } from "react-router";
import { useGet } from "../api/client";
import type { MoneySettings } from "../api/types";
import { configureMoney } from "../format";
import { ThemeSwitch, UserMenu } from "./UserMenu";

const ICONS = {
  dashboard: "M4 10.5 12 4l8 6.5V20H4zM10 20v-5h4v5",
  transactions: "M4 8h13l-3-3M20 16H7l3 3",
  budget: "M3 6h18v12H3zM3 7l9 6.5L21 7",
  analytics: "M5 20V11M12 20V4M19 20v-6",
  utilities: "M13 3 5 14h6l-1 7 8-11h-6z",
  documents: "M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6",
  categories: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  plugins: "M9 3v5M15 3v5M6 8h12v4a6 6 0 0 1-12 0zM12 18v3",
  settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
} as const;
type Page = keyof typeof ICONS;

const PAGES = Object.keys(ICONS) as Page[];
const MAIN: Page[] = ["dashboard", "transactions", "budget", "documents"];

const Icon = ({ path }: { path: string }) => (
  <svg viewBox="0 0 24 24" className="size-5 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <path d={path} />
  </svg>
);

const to = (page: Page) => (page === "dashboard" ? "/" : `/${page}`);

/** The frame around every signed-in page: side bar on a computer, tab bar on a phone. */
export function Shell() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const others = PAGES.filter((page) => !MAIN.includes(page));
  const inOthers = others.some((page) => pathname.startsWith(to(page)));
  // Pages wait for the household's currency, so amounts never show in the wrong one first.
  const money = useGet<MoneySettings>("/settings/money");
  if (money.data) configureMoney(money.data.currency, money.data.number_locale);
  const ready = money.data !== undefined || money.isError;
  const format = money.data ? `${money.data.currency}-${money.data.number_locale}` : "default";
  return (
    <div className="min-h-dvh md:grid md:grid-cols-[14rem_1fr]">
      <nav aria-label={t("nav.label")} className="sticky top-0 hidden h-dvh border-r border-line bg-card p-4 md:block">
        <p className="mb-6 flex items-center gap-2.5 px-2 pt-1 text-lg font-bold tracking-tight">
          <img src="/icon.svg" alt="" className="size-8 rounded-lg" /> {t("app")}
        </p>
        <ul className="space-y-1">
          {PAGES.map((page) => (
            <li key={page} className={page === "categories" ? "mt-3 border-t border-line pt-4" : ""}>
              <NavLink
                to={to(page)}
                end={page === "dashboard"}
                className={({ isActive }) =>
                  `relative flex min-h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors ${isActive ? "bg-tint font-semibold text-accent before:absolute before:inset-y-2 before:-left-4 before:w-1 before:rounded-r before:bg-accent" : "text-soft hover:bg-tint/60 hover:text-ink"}`
                }
              >
                <Icon path={ICONS[page]} /> {t(`nav.${page}`)}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>

      <div className="min-w-0">
        <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 pt-3 md:justify-end md:px-8 md:pt-4">
          <img src="/icon.svg" alt="" className="size-7 md:hidden" />
          <div className="flex items-center gap-2">
            <ThemeSwitch />
            <UserMenu />
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl px-4 pt-4 pb-28 md:px-8 md:pt-4 md:pb-12">
          {/* A new key draws the page again when the currency or number format changes. */}
          {ready && (
            <Fragment key={format}>
              <Outlet />
            </Fragment>
          )}
        </main>
      </div>

      <nav
        aria-label={t("nav.label")}
        className="fixed inset-x-0 bottom-0 z-10 grid grid-cols-5 border-t border-line bg-card pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        {MAIN.map((page) => (
          <NavLink
            key={page}
            to={to(page)}
            end={page === "dashboard"}
            className={({ isActive }) =>
              `flex min-h-15 flex-col items-center justify-center gap-1 text-xs font-medium ${isActive ? "text-accent" : "text-soft"}`
            }
          >
            <Icon path={ICONS[page]} /> {t(`nav.${page}`)}
          </NavLink>
        ))}
        {/* The key closes the menu after moving to another page. */}
        <details key={pathname} className="relative">
          <summary className={`flex min-h-15 list-none flex-col items-center justify-center gap-1 text-xs font-medium [&::-webkit-details-marker]:hidden ${inOthers ? "text-accent" : "text-soft"}`}>
            <Icon path="M5 12h.01M12 12h.01M19 12h.01" /> {t("nav.more")}
          </summary>
          <ul className="card absolute right-2 bottom-full mb-2 w-52 p-2 shadow-lg">
            {others.map((page) => (
              <li key={page}>
                <NavLink to={to(page)} className="flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium">
                  <Icon path={ICONS[page]} /> {t(`nav.${page}`)}
                </NavLink>
              </li>
            ))}
          </ul>
        </details>
      </nav>
    </div>
  );
}
