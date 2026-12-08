import { defineConfig } from "@playwright/test";

const baseURL = process.env.WAREHOUSE_E2E_BASE_URL || "http://127.0.0.1:18081";
if (!["127.0.0.1", "localhost"].includes(new URL(baseURL).hostname)) {
  throw new Error("Warehouse acceptance tests only run against a local Gateway");
}

export default defineConfig({
  testDir: "./tests/browser",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  // A real workflow may include several writes, refreshed snapshots and reloads.
  // Controls still use the independent 10-second action/assertion deadlines.
  timeout: 120000,
  expect: { timeout: 10000 },
  outputDir: "../.runtime/browser-results",
  reporter: [["line"], ["html", { outputFolder: "../.runtime/browser-report", open: "never" }]],
  use: {
    baseURL,
    actionTimeout: 10000,
    viewport: { width: 1440, height: 960 },
    screenshot: "only-on-failure",
    launchOptions: { executablePath: process.env.WAREHOUSE_CHROMIUM_PATH || "/usr/bin/chromium", args: ["--no-sandbox"] },
  },
});
