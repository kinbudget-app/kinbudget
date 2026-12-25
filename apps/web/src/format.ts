// Display formats for money, dates and quantities. Amounts arrive as integer cents and are only
// divided here, for display. Dates are ISO strings ("2026-03-31") read at noon local time, so a
// time zone can never move them to the day before.

// Money is in the household's currency, chosen in Settings, and written the way its number
// format says. The helpers are still called "euros", after the currency they started with.
let LOCALE = "en-IE";
let CURRENCY = "EUR";

const formatter = (options: Intl.NumberFormatOptions = {}) =>
  new Intl.NumberFormat(LOCALE, { style: "currency", currency: CURRENCY, currencyDisplay: "narrowSymbol", ...options });

let money = formatter();
let wholeMoney = formatter({ maximumFractionDigits: 0 });
let priceMoney = formatter({ minimumFractionDigits: 4, maximumFractionDigits: 4 });

/** Use the household's currency and number format from now on. */
export function configureMoney(currency: string, locale: string) {
  if (currency === CURRENCY && locale === LOCALE) return;
  [CURRENCY, LOCALE] = [currency, locale];
  money = formatter();
  wholeMoney = formatter({ maximumFractionDigits: 0 });
  priceMoney = formatter({ minimumFractionDigits: 4, maximumFractionDigits: 4 });
}

export const householdCurrency = () => CURRENCY;

/** How an example amount looks in a currency and number format, for choosing them. */
export const moneyExample = (currency: string, locale: string) =>
  new Intl.NumberFormat(locale, { style: "currency", currency, currencyDisplay: "narrowSymbol" }).format(1234.56);

// `|| 0` turns -0 into 0, so a zero is never written as -€0.00.
export const euros = (cents: number) => money.format((cents || 0) / 100);

/** An amount in any currency, for subscriptions kept in another app. */
export const inCurrency = (cents: number, currency: string) => {
  if (currency === CURRENCY) return euros(cents);
  try {
    return new Intl.NumberFormat(LOCALE, { style: "currency", currency }).format(cents / 100);
  } catch {
    return `${(cents / 100).toFixed(2)} ${currency}`; // not a code the browser knows
  }
};

/** The household currency's sign, such as € or CHF, as amounts show it. */
const currencySign = () => money.formatToParts(0).find((part) => part.type === "currency")?.value ?? CURRENCY;

export const signedEuros = (cents: number) => (cents > 0 ? `+${euros(cents)}` : euros(cents));

/** Reads "1.234,56", "1,234.56", "1'234.56", "12,5" or "12". Returns whole cents, or null if unclear. */
export function parseEuros(text: string): number | null {
  // The household currency's sign or code may be typed too.
  const clean = text
    .replace(/\s/g, "")
    .replaceAll(currencySign(), "")
    .replace(new RegExp(CURRENCY, "i"), "")
    .replaceAll("’", "'");
  const match = /^(-?)(\d{1,3}(?:([.,'])\d{3})+|\d+)(?:([.,])(\d{1,2}))?$/.exec(clean);
  if (!match) return null;
  const [, sign, whole = "", grouping, decimal, part = ""] = match;
  if (grouping && grouping === decimal) return null;
  if (grouping && whole.replaceAll(grouping, "").match(/\D/)) return null;
  // "1.234" could mean one thousand or one euro twenty-three, so ask rather than guess.
  if (grouping && !decimal && whole.split(grouping).length === 2) return null;
  const cents = Number(whole.replace(/\D/g, "")) * 100 + Number(part.padEnd(2, "0"));
  return sign ? -cents : cents;
}

/** Cents as a plain positive number for an input field: 1234 becomes "12.34". */
export const centsToInput = (cents: number) => (Math.abs(cents) / 100).toFixed(2);

const at = (iso: string) => new Date(`${iso}T12:00:00`);

export const shortDate = (iso: string) =>
  at(iso).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });

export const shortMonth = (month: string) =>
  at(`${month}-01`).toLocaleDateString("en-GB", { month: "short", year: "2-digit" });

/** Whole units of the currency, for chart axes. */
export const axisEuros = (cents: number) => wholeMoney.format(cents / 100);

export const dayMonth = (iso: string) =>
  at(iso).toLocaleDateString("en-GB", { day: "2-digit", month: "short" });

export const monthName = (month: string) =>
  at(`${month}-01`).toLocaleDateString("en-GB", { month: "long", year: "numeric" });

export const dateTime = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

const pad = (n: number) => String(n).padStart(2, "0");

/** A date as "YYYY-MM-DD" in local time, as the API expects. */
export const isoDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

export function shiftMonth(month: string, by: number): string {
  const [year = 0, number = 1] = month.split("-").map(Number);
  return isoDay(new Date(year, number - 1 + by, 1)).slice(0, 7);
}

/** The first and last day of a "YYYY-MM" month, for date filters. */
export function monthRange(month: string): { start: string; end: string } {
  const [year = 0, number = 1] = month.split("-").map(Number);
  return { start: `${month}-01`, end: isoDay(new Date(year, number, 0)) };
}

/** Reads "250" or "12,5" into thousandths. "1.234" is refused, as it could mean 1234. */
export function parseQuantity(text: string): number | null {
  const match = /^(\d{1,9})(?:[.,](\d{1,2}))?$/.exec(text.replace(/\s/g, ""));
  if (!match) return null;
  const [, whole = "", part = ""] = match;
  return Number(whole) * 1000 + Number(part.padEnd(3, "0"));
}

export const quantity = (milli: number) => (milli / 1000).toLocaleString(LOCALE, { maximumFractionDigits: 2 });

/** A price per unit (kWh, m³, L or kg), given in thousandths of a cent. */
export const unitPrice = (millicents: number) => priceMoney.format(millicents / 100_000);

/** Tenths of a percent, signed: 294 is "+29.4%". */
export const percent = (tenths: number) => `${tenths > 0 ? "+" : ""}${(tenths / 10).toFixed(1)}%`;
