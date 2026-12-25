import { defineConfig } from "@playwright/test";

const url = "http://127.0.0.1:8023";

// The README screenshots, taken on a demo database with an invented household.
export default defineConfig({
  testDir: "screenshots",
  workers: 1,
  timeout: 120_000,
  use: {
    baseURL: url,
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 1.5,
    colorScheme: "dark",
  },
  outputDir: "test-results/screenshots",
  webServer: {
    command: "uv run --project ../api python ../api/tests/demo_server.py",
    url: `${url}/health/ready`,
    reuseExistingServer: false,
    timeout: 180_000,
  },
});
