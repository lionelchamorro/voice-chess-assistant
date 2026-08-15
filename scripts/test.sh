#!/usr/bin/env bash
# Repo-root test gate for orq-lite (team.json `test_argv`).
#
# Runs both halves of the workspace. The pnpm leg includes the Playwright e2e
# suite, which starts the real example server and drives a browser — that is
# deliberate: it is the durable form of the browser verification the `qa` role
# would otherwise have to improvise, and it is the only check that covers the
# board/speech choreography end to end.
#
# Set VOICE_CHESS_SKIP_E2E=1 to run only the fast unit suites.
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> pytest (packages/voice-chess-server)"
uv run pytest -q --timeout=120

if [[ "${VOICE_CHESS_SKIP_E2E:-0}" == "1" ]]; then
  echo "==> vitest only (VOICE_CHESS_SKIP_E2E=1)"
  pnpm --filter @voice-chess/react test
else
  echo "==> vitest + playwright (all workspace projects)"
  pnpm -r --if-present test
fi
