import { defineConfig } from "@playwright/test";

// Runs against the local compose stack (http://127.0.0.1:8080). Uses the installed Microsoft Edge: no browser download.
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://127.0.0.1:8080",
    channel: "msedge",
    headless: true,
    trace: "retain-on-failure",
    // Local production rehearsal only (Caddy's internal certificate): E2E_IGNORE_HTTPS_ERRORS=1.
    ignoreHTTPSErrors: !!process.env.E2E_IGNORE_HTTPS_ERRORS,
  },
});
