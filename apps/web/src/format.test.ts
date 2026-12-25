import { expect, test } from "vitest";
import { configureMoney, euros, inCurrency, monthRange, parseEuros, shiftMonth, parseQuantity } from "./format";

test.each([
  ["12", 1200],
  ["12,5", 1250],
  ["12.50", 1250],
  ["1.234,56", 123456],
  ["1,234.56", 123456],
  ["-3,07", -307],
  ["€ 8,90", 890],
  ["0,29", 29],
])("reads %s", (text, cents) => expect(parseEuros(text)).toBe(cents));

test.each(["", "abc", "1.234", "1,234", "1.2.3", "12,345,6", "1.234.56"])("rejects %s", (text) =>
  expect(parseEuros(text)).toBeNull(),
);

test("months", () => {
  expect(shiftMonth("2026-01", -1)).toBe("2025-12");
  expect(monthRange("2028-02")).toEqual({ start: "2028-02-01", end: "2028-02-29" });
});

test.each([
  ["250", 250_000],
  ["12,5", 12_500],
  ["0.25", 250],
])("reads the quantity %s", (text, milli) => expect(parseQuantity(text)).toBe(milli));

test.each(["1.234", "-3", ""])("rejects the quantity %s", (text) => expect(parseQuantity(text)).toBeNull());

test("another household currency and number format", () => {
  configureMoney("CHF", "de-CH");
  try {
    expect(euros(123456)).toMatch(/^CHF.1['’]234\.56$/);
    expect(parseEuros("CHF 1'234.50")).toBe(123450);
    expect(parseEuros("1’234.50")).toBe(123450);
    expect(parseEuros("€ 8,90")).toBeNull(); // another currency's sign
    expect(inCurrency(999, "EUR")).toMatch(/EUR|€/);
    expect(inCurrency(999, "CHF")).toBe(euros(999));
  } finally {
    configureMoney("EUR", "en-IE");
  }
  expect(euros(123456)).toBe("€1,234.56");
});
