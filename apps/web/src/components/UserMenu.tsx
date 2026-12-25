import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router";
import { api, useGet, useSave } from "../api/client";
import { setTheme, useIsDark } from "../theme";

/** Switches between light and dark. The "match device" choice is still available in settings. */
export function ThemeSwitch() {
  const { t } = useTranslation();
  const dark = useIsDark();
  return (
    <button
      type="button"
      className="grid size-11 place-items-center rounded-full border border-line bg-card text-soft hover:bg-tint hover:text-ink sm:size-10"
      aria-label={dark ? t("user.toLight") : t("user.toDark")}
      onClick={() => setTheme(dark ? "light" : "dark")}
    >
      <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d={dark ? "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" : "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"} />
      </svg>
    </button>
  );
}

/** The signed-in user in the top right corner, with a menu for settings and signing out. */
export function UserMenu() {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const username = useGet<{ username: string }>("/auth/me").data?.username ?? "";
  // Open only on the page where it was opened, so moving to another page closes it.
  const [openAt, setOpenAt] = useState<string | null>(null);
  const open = openAt === pathname;
  const root = useRef<HTMLDivElement>(null);
  const signOut = useSave(
    () => api("/auth/logout", "POST"),
    () => window.location.assign("/"),
  );

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpenAt(null);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpenAt(null);
      root.current?.querySelector("button")?.focus();
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const item = "flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-sm font-medium hover:bg-tint";
  return (
    <div ref={root} className="relative">
      <button
        type="button"
        className="flex min-h-11 items-center gap-2.5 rounded-full border border-line bg-card py-1 pr-3 pl-1 text-sm font-medium hover:bg-tint sm:min-h-10"
        aria-expanded={open}
        aria-controls="user-menu"
        aria-label={t("user.menu", { name: username })}
        onClick={() => setOpenAt(open ? null : pathname)}
      >
        <span className="grid size-8 place-items-center rounded-full bg-accent text-accent-ink uppercase" aria-hidden>
          {username.charAt(0) || "?"}
        </span>
        <span className="max-w-32 truncate max-sm:sr-only">{username}</span>
        <svg viewBox="0 0 24 24" className="size-4 shrink-0 text-soft max-sm:hidden" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="m6 9 6 6 6-6" />
        </svg>
      </button>
      {open && (
        <div id="user-menu" className="card absolute right-0 z-20 mt-2 w-56 p-2 shadow-lg">
          <p className="truncate px-3 py-2 text-sm text-soft">{t("user.signedInAs", { name: username })}</p>
          <Link to="/settings" className={item}>
            {t("nav.settings")}
          </Link>
          <button type="button" className={`${item} text-left`} disabled={signOut.isPending} onClick={() => signOut.mutate(undefined)}>
            {t("settings.signOut")}
          </button>
        </div>
      )}
    </div>
  );
}
