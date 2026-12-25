import type { ReactNode } from "react";

const TONES = {
  info: "bg-tint",
  good: "bg-in-tint text-in",
  warn: "bg-warn-tint text-warn",
  bad: "bg-bad-tint text-bad",
};

/** A message in a tinted box. "bad" is announced at once to screen readers. */
export function Notice({ tone = "info", children }: { tone?: keyof typeof TONES; children: ReactNode }) {
  return (
    <div role={tone === "bad" ? "alert" : "status"} className={`rounded-lg px-4 py-3 text-sm ${TONES[tone]}`}>
      {children}
    </div>
  );
}

/** The message of a failed request, or nothing. */
export const Problem = ({ error }: { error: Error | null }) =>
  error && <Notice tone="bad">{error.message}</Notice>;

/** A short status label, such as "To review". */
export function Tag({ tone, children }: { tone: keyof typeof TONES; children: ReactNode }) {
  return (
    <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${TONES[tone]}`}>
      {children}
    </span>
  );
}

/** Open for as long as it is rendered. */

const EMPTY_ICONS = {
  documents: "M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6",
  transactions: "M4 8h13l-3-3M20 16H7l3 3",
  utilities: "M13 3 5 14h6l-1 7 8-11h-6z",
  chart: "M5 20V11M12 20V4M19 20v-6",
} as const;

/** What a list or chart shows before there is anything in it. Say what to do next, not only what is missing. */
export function Empty(props: { icon: keyof typeof EMPTY_ICONS; children: ReactNode; action?: ReactNode; compact?: boolean }) {
  return (
    <div className={`flex flex-col items-center gap-3 text-center ${props.compact ? "py-4" : "card px-6 py-10"}`}>
      <span className="grid size-11 place-items-center rounded-full bg-tint text-accent" aria-hidden>
        <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d={EMPTY_ICONS[props.icon]} />
        </svg>
      </span>
      <p className="max-w-sm text-soft text-pretty">{props.children}</p>
      {props.action}
    </div>
  );
}

/** A warning triangle, shown beside text that already says what is wrong. */
export function Warning() {
  return (
    <svg viewBox="0 0 24 24" className="inline size-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d="M12 3 2 20h20zM12 10v4M12 17.5v.01" />
    </svg>
  );
}
