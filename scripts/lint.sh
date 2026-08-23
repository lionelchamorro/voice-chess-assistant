#!/usr/bin/env bash
# Repo-root lint gate for orq-lite (team.json `lint_argv`).
#
# The workspace is polyglot: a Python server under packages/voice-chess-server
# and a pnpm workspace for the core/react packages, the examples and the e2e
# suite. A gate that only checked one of them would report green while an agent
# had broken the other, so both run here and the first failure wins.
#
# ruff is pinned to the same version the prek hook uses, so a commit that
# passes the hook passes this gate.
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> ruff check"
uvx "ruff@0.15.4" check .

echo "==> ruff format --check"
uvx "ruff@0.15.4" format --check .

echo "==> tsc --noEmit (all workspace projects)"
pnpm -r --if-present typecheck
