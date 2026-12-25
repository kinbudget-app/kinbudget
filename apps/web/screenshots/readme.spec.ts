import { expect, test, type Page } from "@playwright/test";

const OUT = "../../docs/screenshots";

async function shoot(page: Page, path: string, heading: string, name: string, scrollTo?: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
  await page.waitForLoadState("networkidle");
  if (scrollTo) {
    const top = await page.getByRole("heading", { name: scrollTo }).evaluate((el) => el.getBoundingClientRect().top);
    await page.evaluate((y) => window.scrollTo(0, y), top - 140);
  }
  await page.waitForTimeout(1_500); // let the charts finish drawing
  await page.screenshot({ path: `${OUT}/${name}.png` });
}

test("README screenshots", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("Password").fill("demo household password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Dashboard" })).toBeVisible();

  await shoot(page, "/", "Dashboard", "dashboard");
  await shoot(page, "/budget", "Budget", "budget");
  await shoot(page, "/transactions", "Transactions", "transactions");
  await shoot(page, "/analytics", "Analytics", "analytics");
  await shoot(page, "/utilities", "Utilities", "utilities", "Latest bill");
});
