import { expect, test, type Page } from "@playwright/test";

const phone = Boolean(process.env.PHONE);
const pdf = (name: string) => `test-results/server/${name}.pdf`;
const shot = (page: Page, name: string) =>
  page.screenshot({ path: `test-results/shots/${phone ? "phone" : "desktop"}-${name}.png`, fullPage: true });

async function go(page: Page, name: string) {
  const nav = page.getByRole("navigation").filter({ visible: true });
  const link = nav.getByRole("link", { name, exact: true });
  if (phone && !(await link.isVisible())) await nav.getByText("More").click();
  await link.click();
  await expect(page.getByRole("heading", { level: 1, name })).toBeVisible();
}

async function fits(page: Page) {
  const extra = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  expect(extra, "page scrolls sideways").toBeLessThanOrEqual(0);
}

test("a household month, from sign-in to totals", async ({ page }) => {
  const dialog = page.getByRole("dialog");
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("status of 4")) problems.push(message.text());
  });

  await page.goto("/");
  await page.getByLabel("Password").fill("wrong password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Wrong username or password.")).toBeVisible();
  await page.getByLabel("Password").fill("browser test password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Nothing needs your attention.")).toBeVisible();

  // Email import is off by default: upload by hand is the only way in.
  await go(page, "Documents");
  await expect(page.getByRole("button", { name: "Upload PDF" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Check email" })).toHaveCount(0);
  await expect(page.getByText(/email import/i)).toHaveCount(0);

  // A statement that does not add up is refused.
  await page.setInputFiles("input[type=file][accept*=pdf]", pdf("broken"));
  await expect(page.getByText("This statement cannot be added")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add to transactions" })).toBeDisabled();
  await page.getByRole("button", { name: "Delete statement" }).click();
  await dialog.getByRole("button", { name: "Delete statement" }).click();
  await expect(page.getByText("No statements yet.")).toBeVisible();

  // A CSV from another bank: say which column is which, and the rows are checked like a PDF.
  const csv = [
    "Date;Description;Debit;Credit;Balance",
    "02/04/2026;SHOP ONE;12,50;;987,50",
    "05/04/2026;PAY EMPLOYER;;1.500,00;2.487,50",
  ].join("\n");
  await page.setInputFiles("input[type=file][accept*=csv]", { name: "bank.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await expect(dialog.getByText("2 rows found")).toBeVisible();
  await dialog.getByLabel("Amounts are in").selectOption("split");
  await dialog.getByLabel("Money out column").selectOption({ label: "Debit" });
  await dialog.getByLabel("Money in column").selectOption({ label: "Credit" });
  await dialog.getByLabel("Balance column (optional)").selectOption({ label: "Balance" });
  await fits(page);
  await shot(page, "csv");
  await dialog.getByRole("button", { name: "Check and add" }).click();
  await expect(page.getByText("Every row adds up to the closing balance.")).toBeVisible();
  await page.getByRole("button", { name: "Delete statement" }).click();
  await dialog.getByRole("button", { name: "Delete statement" }).click();
  await expect(page.getByText("No statements yet.")).toBeVisible();

  // A good one is previewed, then added.
  await page.setInputFiles("input[type=file][accept*=pdf]", pdf("march"));
  await expect(page.getByText("Every row adds up to the closing balance.")).toBeVisible();
  await fits(page);
  await shot(page, "statement");
  await page.getByRole("button", { name: "Add to transactions" }).click();
  await expect(page.getByRole("button", { name: "Remove from transactions" })).toBeVisible();

  // Dashboard: 1,348.37 spent. The 100.00 withdrawal and the pending hold are not included.
  await go(page, "Dashboard");
  await expect(page.getByText("March 2026")).toBeVisible();
  await expect(page.getByText("€1,348.37")).toBeVisible();
  await expect(page.getByText("€2,010.00")).toBeVisible();
  await expect(page.getByText("€100.00")).toBeVisible(); // cash
  await fits(page);
  await shot(page, "dashboard");

  // Classify one transaction and turn it into a rule.
  await go(page, "Transactions");
  await expect(page.getByRole("link", { name: "Export CSV" })).toHaveAttribute("href", /\/api\/export\/transactions\.csv\?/);
  await expect(page.getByRole("group", { name: "Month" })).toContainText("All dates");
  await page.getByRole("searchbox").fill("mercado azul");
  await expect(page.getByText("3 transactions")).toBeVisible();
  await page.getByRole("button", { name: /MERCADO AZUL.*75\.12/s }).click();
  await dialog.getByLabel("Category").selectOption({ label: "Supermarket" });
  await dialog.getByLabel("Merchant").fill("Mercado Azul");
  await dialog.getByRole("button", { name: "Save" }).click();
  await page.getByRole("button", { name: "Create a rule" }).click();
  await expect(page.getByText("Matches 3 transactions. 1 is confirmed and will not change.")).toBeVisible();
  await shot(page, "rule");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Automatic", { exact: true }).filter({ visible: true })).toHaveCount(2);

  // A refund first looks like income. Marked as an expense, it reduces spending instead.
  await page.getByRole("button", { name: /\+€10\.00/ }).click();
  await dialog.getByLabel("Type").selectOption({ label: "Expense" });
  await dialog.getByRole("button", { name: "Save" }).click();
  await page.getByRole("button", { name: "Not now" }).click();

  // Spend 30.00 of the withdrawn cash.
  await page.getByRole("button", { name: "Add transaction" }).click();
  await dialog.getByLabel("Date").fill("2026-03-10");
  await dialog.getByLabel("Amount").fill("30,00");
  await dialog.getByLabel("Description").fill("Feira");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await page.getByRole("searchbox").fill("");
  await expect(page.getByText("11 transactions")).toBeVisible();
  await fits(page);
  await shot(page, "transactions");

  // The rule also fills in the next month.
  await go(page, "Documents");
  await page.setInputFiles("input[type=file][accept*=pdf]", pdf("april"));
  await page.getByRole("button", { name: "Add to transactions" }).click();
  await go(page, "Dashboard");
  await expect(page.getByText("April 2026")).toBeVisible();
  await page.getByRole("button", { name: "Previous month" }).click();
  await expect(page.getByText("€1,368.37")).toBeVisible(); // 1,348.37 - 10.00 refund + 30.00 cash
  await expect(page.getByText("€2,000.00")).toBeVisible();
  await expect(page.getByText("€70.00")).toBeVisible();

  // Analytics compares April with March.
  await go(page, "Analytics");
  await expect(page.getByText("Change from March 2026")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Spending by category" })).toBeVisible();
  await page.getByRole("button", { name: /Groceries/ }).click();
  await expect(page.getByRole("heading", { name: "Groceries by month" })).toBeVisible();
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await fits(page);
  await shot(page, "analytics");

  // Budget: 500.00 set aside for supermarkets in March leaves the rest of March's income to budget.
  await go(page, "Budget");
  await page.getByRole("button", { name: "Previous month" }).click();
  await expect(page.getByRole("group", { name: "Month" })).toContainText("March 2026");
  const planned = page.getByLabel("Budgeted for Supermarket");
  await planned.fill("500,00");
  await planned.press("Enter");
  await expect(page.getByText("€1,500.00")).toBeVisible();
  await page.getByRole("button", { name: "Supermarket" }).click();
  await expect(page.getByRole("heading", { name: "Supermarket activity" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "50/30/20 check" })).toBeVisible();
  await fits(page);
  await shot(page, "budget");

  // Two electricity bills are compared. They do not change spending.
  await go(page, "Utilities");
  await expect(page.getByText("No electricity bills yet.")).toBeVisible();
  for (const [start, end, used, total] of [
    ["2026-01-01", "2026-01-31", "250", "42,50"],
    ["2026-02-01", "2026-02-28", "300", "55,00"],
  ] as const) {
    await page.getByRole("button", { name: "Add bill" }).click();
    await dialog.getByLabel("Provider").fill("Luz Azul");
    await dialog.getByLabel("Period from").fill(start);
    await dialog.getByLabel("Period to").fill(end);
    await dialog.getByLabel("Used (kWh)").fill(used);
    await dialog.getByLabel("Total to pay").fill(total);
    await dialog.getByLabel("Invoice PDF (optional)").setInputFiles(pdf(start < "2026-02" ? "march" : "april"));
    await dialog.getByRole("button", { name: "Save" }).click();
    // A statement cannot double as a bill. Without the file, the bill is saved.
    await expect(dialog.getByText("This file is a bank statement")).toBeVisible();
    await dialog.getByLabel("Invoice PDF (optional)").setInputFiles([]);
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toHaveCount(0);
  }
  await expect(page.getByText("+29.4%")).toBeVisible();
  await expect(page.getByText("+7.8%")).toBeVisible();
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await fits(page);
  await shot(page, "utilities");

  // A payment in a utility category shows on its view.
  await go(page, "Transactions");
  await page.getByRole("button", { name: "Add transaction" }).click();
  await dialog.getByLabel("Date").fill("2026-04-12");
  await dialog.getByLabel("Amount").fill("24,00");
  await dialog.getByLabel("Description").fill("GAS TESTE");
  await dialog.getByLabel("Category").selectOption({ label: "Gas" });
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await go(page, "Utilities");
  await page.getByRole("button", { name: "Gas", exact: true }).click();
  await expect(page.getByText("Over 1 month with a payment")).toBeVisible();
  await fits(page);
  await shot(page, "gas");

  // A utility of the household's own gets its own tab, category and bills in litres.
  await page.getByRole("button", { name: "+ Add utility" }).click();
  await dialog.getByLabel("Name", { exact: true }).fill("Heating oil");
  await dialog.getByLabel("Bills measured in").selectOption({ label: "L" });
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Heating oil" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText("No heating oil bills yet.")).toBeVisible();
  await page.getByRole("button", { name: "Add bill" }).click();
  await expect(dialog.getByLabel("Utility", { exact: true })).toHaveValue("Heating oil");
  await dialog.getByLabel("Provider").fill("Petróleo Norte");
  await dialog.getByLabel("Period from").fill("2026-01-01");
  await dialog.getByLabel("Period to").fill("2026-03-31");
  await dialog.getByLabel("Used (L)").fill("500");
  await dialog.getByLabel("Total to pay").fill("610,00");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Latest bill" })).toBeVisible();
  await fits(page);
  await shot(page, "custom-utility");

  await go(page, "Categories");
  await fits(page);
  await shot(page, "categories");

  // A second bank account can be added, renamed and removed again.
  await page.getByRole("button", { name: /Account menu/ }).click();
  await page.locator("#user-menu").getByRole("link", { name: "Settings" }).click();
  // Another person in the household, who can be given a new password and removed.
  await page.getByPlaceholder("Username").fill("anna");
  await page.getByPlaceholder("Password (at least 8 characters)").fill("anna long password");
  await page.getByRole("button", { name: "Add person" }).click();
  const anna = page.getByRole("listitem").filter({ hasText: "anna" });
  await expect(anna).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: "(you)" })).toBeVisible();
  await anna.getByRole("button", { name: "Set a new password" }).click();
  await anna.getByPlaceholder("New password for anna").fill("another long password");
  await anna.getByRole("button", { name: "Save" }).click();
  await expect(anna.getByPlaceholder("New password for anna")).toHaveCount(0);
  await anna.getByRole("button", { name: "Remove" }).click();
  await dialog.getByRole("button", { name: "Remove" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "anna" })).toHaveCount(0);

  await page.getByPlaceholder("Account name").fill("Savings");
  await page.getByRole("button", { name: "Add account" }).click();
  await expect(page.getByText("Savings", { exact: true })).toBeVisible();
  await page.getByRole("listitem").filter({ hasText: "Savings" }).getByRole("button", { name: "Delete" }).click();
  await dialog.getByRole("button", { name: "Delete account" }).click();
  await expect(page.getByText("Savings", { exact: true })).toHaveCount(0);
  await page.getByLabel("Account type").selectOption("credit");
  await page.getByPlaceholder("Account name").fill("Visa");
  await page.getByRole("button", { name: "Add account" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: "Visa" }).getByText("Credit card")).toBeVisible();
  await page.getByRole("listitem").filter({ hasText: "Visa" }).getByRole("button", { name: "Delete" }).click();
  await dialog.getByRole("button", { name: "Delete account" }).click();
  await expect(page.getByText("Visa", { exact: true })).toHaveCount(0);

  // The household's currency relabels amounts everywhere, and is never a conversion.
  await page.getByRole("combobox", { name: "Currency" }).selectOption("CHF");
  await page.getByLabel("Amounts look like").selectOption("de-CH");
  await expect(page.getByText("They are not converted")).toBeVisible();
  await page.getByRole("button", { name: "Save" }).first().click();
  await go(page, "Dashboard");
  await expect(page.getByText(/^▼ CHF.\d.*'\d{3}\.\d\d less$/).first()).toBeVisible();
  await fits(page);
  await shot(page, "francs");
  await page.getByRole("button", { name: /Account menu/ }).click();
  await page.locator("#user-menu").getByRole("link", { name: "Settings" }).click();
  await page.getByRole("combobox", { name: "Currency" }).selectOption("EUR");
  await page.getByLabel("Amounts look like").selectOption("en-IE");
  await page.getByRole("button", { name: "Save" }).first().click();
  await expect(page.getByRole("button", { name: "Save" }).first()).toBeDisabled();

  // Plugins are cluster services added by name. Email import is off here, and still manageable.
  await go(page, "Plugins");
  await expect(page.getByText("Email import is turned off for this installation")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Gmail service" })).toBeVisible();
  await page.getByRole("button", { name: "Add plugin" }).click();
  await dialog.getByLabel("Name", { exact: true }).fill("Mail reader");
  await dialog.getByLabel("Cluster namespace").fill("mail");
  await dialog.getByRole("textbox", { name: /^Service name/ }).fill("reader");
  await expect(dialog.getByText("http://reader.mail.svc.cluster.local:3000")).toBeVisible();
  await dialog.getByLabel("Cluster namespace").fill("Not Valid");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeVisible(); // the browser refuses a name Kubernetes would not allow
  await dialog.getByLabel("Cluster namespace").fill("mail");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: "Mail reader" })).toBeVisible();
  await page.getByRole("button", { name: "Use for email import" }).click();
  await expect(page.getByText("In use", { exact: true })).toBeVisible();
  await fits(page);
  await shot(page, "plugins");
  await page.getByRole("button", { name: "Remove" }).click();
  await dialog.getByRole("button", { name: "Remove" }).click();
  await expect(page.getByRole("heading", { name: "Mail reader" })).toHaveCount(0);

  // Another service at an address on the home network, such as Docker on another computer.
  await page.getByRole("button", { name: "Add plugin" }).click();
  await dialog.getByLabel("Name", { exact: true }).fill("Subscriptions");
  await dialog.getByLabel("Type").selectOption("other");
  await expect(dialog.getByLabel("API key (optional)")).toHaveCount(0);
  await dialog.getByLabel("Where it runs").selectOption("address");
  await dialog.getByLabel("Host name or IP address").fill("192.168.1.20");
  await dialog.getByLabel("Port").fill("8282");
  await expect(dialog.getByText("http://192.168.1.20:8282")).toBeVisible();
  await dialog.getByLabel("Host name or IP address").fill("8.8.8.8");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog.getByText(/own network/)).toBeVisible(); // a public address is refused
  await dialog.getByLabel("Host name or IP address").fill("192.168.1.20");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: "Subscriptions" })).toBeVisible();
  await expect(page.getByText("Other service", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Use for email import" })).toHaveCount(0);
  await fits(page);
  await page.getByRole("button", { name: "Remove" }).click();
  await dialog.getByRole("button", { name: "Remove" }).click();
  await expect(page.getByRole("heading", { name: "Subscriptions" })).toHaveCount(0);
  await page.getByRole("button", { name: /Account menu/ }).click();
  await page.locator("#user-menu").getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Personal settings" })).toBeVisible();
  // The header switch and the settings choice stay in step.
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.getByRole("radio", { name: "Dark" })).toBeChecked();
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.getByRole("radio", { name: "Light" })).toBeChecked();
  await fits(page);
  await page.getByRole("button", { name: /Account menu/ }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  expect(problems).toEqual([]);
});
