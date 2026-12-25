import { defineConfig } from "@playwright/test";

const url = "http://127.0.0.1:8021";

// One story per screen size, on a fresh database each run.
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 60_000,
  use: {
    baseURL: url,
    viewport: process.env.PHONE ? { width: 390, height: 844 } : { width: 1280, height: 850 },
    hasTouch: Boolean(process.env.PHONE),
    trace: "retain-on-failure",
  },
  outputDir: "test-results/run",
  webServer: {
    command: "uv run --project ../api python ../api/tests/e2e_server.py",
    url: `${url}/health/ready`,
    reuseExistingServer: false,
  },
});
