import type { Transaction } from "../../api/types";
import { euros, signedEuros } from "../../format";

/** A transaction amount: signed, teal when money comes in, grey for a transfer. */
export function Amount({ item }: { item: Pick<Transaction, "amount_cents" | "kind"> }) {
  if (item.kind === "transfer") return <span className="num text-soft">{euros(item.amount_cents)}</span>;
  return (
    <span className={`num font-medium ${item.amount_cents > 0 ? "text-in" : ""}`}>
      {signedEuros(item.amount_cents)}
    </span>
  );
}

/** "A + B = C" with a caption under each figure. Colour is never the only sign of a negative. */
export function Equation({ parts }: { parts: { label: string; cents: number | null; strong?: boolean }[] }) {
  const signs = ["+", "="];
  return (
    <div className="flex items-start justify-around gap-1 text-center">
      {parts.map((part, index) => (
        <div key={part.label} className="contents">
          {index > 0 && (
            <span className="pt-0.5 text-lg text-soft" aria-hidden>
              {signs[index - 1]}
            </span>
          )}
          <div className="min-w-0">
            <p className={`num ${part.strong ? "text-lg font-semibold" : "font-medium"} ${negative(part.cents)}`}>
              {part.cents === null ? "—" : euros(part.cents)}
            </p>
            <p className="text-xs font-medium text-soft">{part.label}</p>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Negative money is amber. Positive stays the normal text colour. */
export const negative = (cents: number | null) => (cents !== null && cents < 0 ? "text-warn" : "");
