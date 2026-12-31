import { defineConfig, devices } from "@playwright/test";

// Needs the app running: make up. Each test makes its own account.
export default defineConfig({
  testDir: "e2e",
  workers: 1, // the tests share one database
  retries: 0,
  reporter: "list",
  use: {
    baseURL: process.env.APP_URL ?? "http://localhost:5173",
    launchOptions: { executablePath: process.env.CHROME_PATH },
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
});
