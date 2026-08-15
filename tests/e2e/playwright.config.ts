import { defineConfig, devices } from "@playwright/test";
import { fileURLToPath } from "node:url";
import path from "node:path";

const currentDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(currentDir, "../..");
const exampleServerDir = path.resolve(repoRoot, "examples/server");
const isCI = Boolean(process.env.CI);

export default defineConfig({
  testDir: "./specs",
  fullyParallel: true,
  forbidOnly: isCI,
  retries: isCI ? 2 : 1,
  // A cold checkout runs both specs in parallel against four just-started
  // servers, and pays for Vite's first transform and the server's first import
  // of the voice stack at the same time. The default 5s/30s budgets are sized
  // for a warm machine and the session is still "connecting" when they expire.
  // This suite is the orq-lite test gate and agent worktrees always start cold,
  // so a cold-start timeout here would reach every downstream role as a
  // regression that is not there.
  expect: { timeout: 30_000 },
  timeout: 120_000,
  ...(isCI ? { workers: 1 } : {}),
  reporter: [["html", { open: "never" }], ["list"]],
  use: {
    baseURL: process.env.TEST_BASE_URL || "http://127.0.0.1:5173",
    trace: "on-first-retry",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: "./.venv/bin/uvicorn voice_chess_example_server.main:app --host 127.0.0.1 --port 7860",
      cwd: exampleServerDir,
      url: "http://127.0.0.1:7860/health",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "pnpm --filter @voice-chess/example-web exec vite --host 127.0.0.1 --port 5173",
      cwd: repoRoot,
      url: process.env.TEST_BASE_URL || "http://127.0.0.1:5173",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command:
        "./.venv/bin/uvicorn voice_chess_example_server.main:app --host 127.0.0.1 --port 9003",
      cwd: exampleServerDir,
      url: "http://127.0.0.1:9003/health",
      // Demo 2 is often left running locally on these ports; reuse it there,
      // but always start fresh in CI.
      reuseExistingServer: !isCI,
      timeout: 120_000,
      env: {
        VOICE_CHESS_PORT: "9003",
        VOICE_CHESS_CORS_ORIGINS: '["http://localhost:9002","http://127.0.0.1:9002"]',
      },
    },
    {
      command: "pnpm --filter @voice-chess/example-web2 exec vite --host 127.0.0.1 --port 9002",
      cwd: repoRoot,
      url: process.env.DEMO2_BASE_URL || "http://127.0.0.1:9002",
      reuseExistingServer: !isCI,
      timeout: 120_000,
    },
  ],
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
