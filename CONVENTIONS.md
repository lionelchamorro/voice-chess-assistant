# Conventions

Repository rules for anyone — human or agent — changing this codebase. These
are the invariants; `docs/architecture.md` explains the design behind them.

## Gates

Two commands decide whether a change is acceptable. Both run from the
repository root and both cover the whole polyglot workspace:

```bash
./scripts/lint.sh    # ruff check + ruff format --check + tsc --noEmit (all projects)
./scripts/test.sh    # pytest + vitest + Playwright e2e
```

`VOICE_CHESS_SKIP_E2E=1 ./scripts/test.sh` skips the browser leg while
iterating. **Never commit having only run the fast leg** — the e2e specs are
the only coverage of the speech/board choreography.

Do not weaken a gate to make a change pass. If a gate is wrong, fix the gate
in its own commit and say why.

## Layering

Three layers, and the dependency direction never reverses:

| Layer | Package | Owns |
|---|---|---|
| Protocol | `packages/voice-chess-core` | the board WebSocket contract |
| Backend | `packages/voice-chess-server` | session state, chess legality, Pipecat runtime, signaling |
| Frontend | `packages/voice-chess-react` | React board state, transport negotiation, rendering |

**The backend is the source of truth** for legal moves, FEN/PGN state, live vs
review mode, and annotations. The frontend may render optimistically, but it
always reconciles against server events. Never add a rule to the frontend that
lets it disagree with the server about legality.

Voice media (`smallwebrtc` via `/api/offer`) and board state (WebSocket at
`/ws/sessions/{session_id}/board`) stay on separate transports. Do not merge
them; the split is what keeps media latency independent of domain events.

## The protocol contract lives in three files

A protocol change is only complete when all three agree:

- `packages/voice-chess-core/schemas/*.schema.json` — the canonical JSON Schema
- `packages/voice-chess-core/src/types.ts` — the TypeScript view
- `packages/voice-chess-server/voice_chess_server/schemas/protocol.py` — the Pydantic view

Changing one and not the others is the most common way to break this repo, and
neither gate will always catch it. Adding a field is backward compatible;
renaming or removing one is not — treat that as a breaking change and update
every consumer in the same commit.

## Speech-synchronised narration

The coach emits one continuous narration containing inline markers that the
board executes on the exact spoken word. The marker vocabulary is fixed:

`[[move <uci>]]`, `[[goto <n>]]`, `[[next <san>]]`, `[[var <san>]]`,
`[[varback]]`, `[[endvar]]`, `[[reset]]`

Rules:

- Marker parsing is incremental over a streamed token feed. Any change to
  `services/narration.py` must keep working when a marker is split across
  chunks — the existing tests cover this, do not relax them.
- `[[reset]]` destroys a loaded game. It must never be emitted while a PGN is
  loaded.
- Board actions fire on speech timing, never ahead of the audio. If you find
  yourself dispatching an action at tool-call time, that is the bug.

Design notes: `docs/speech-action-sync.md`.

## Python

- Python 3.12, `uv` workspace. Dependencies go in the relevant
  `pyproject.toml`; `uv.lock` is committed and the `uv-lock` prek hook keeps it
  current.
- `ruff` is pinned to **0.15.4** in both the prek hook and `scripts/lint.sh`.
  Lint exceptions belong in `[tool.ruff.lint.per-file-ignores]` at the root,
  centrally, with a comment saying why — not as scattered `# noqa`. A bare
  `# noqa` with no reason will be rejected.
- Full type annotations; `X | None` over `Optional[X]`. `pyright` is configured
  in strict mode.
- Logging is `structlog`, never `print`. Never log secrets, FENs tied to a
  user, or provider credentials.
- Domain-specific exceptions; no bare `except: pass`.

## TypeScript

- pnpm workspace, Node 20+, strict mode everywhere. Every project must pass
  `tsc --noEmit`.
- React components stay controlled by session state from the server; local
  state is for presentation only.

## Tests

- `packages/voice-chess-server/tests` — pytest, `asyncio_mode = "auto"`. Mock
  at boundaries (providers, engine, transport), never at internals.
- `packages/voice-chess-react` — vitest.
- `tests/e2e` — Playwright. The config starts the real example server and Vite
  for both demos (ports 7860/5173 for demo 1, 9003/9002 for demo 2). The first
  run on a cold checkout is slow (~45s for a spec) and `demo2-study` may lose
  its first attempt and pass on retry; that is cold-start contention, not a
  regression. A failure that reproduces on a warm run is real.
- A behaviour worth claiming in a review is worth a test. "I ran it manually"
  is not evidence; a failing-then-passing test is.

## Browser and API verification

For QA that needs a running system:

```bash
# demo 1
uv run --project examples/server uvicorn voice_chess_example_server.main:app --host 127.0.0.1 --port 7860
pnpm --filter @voice-chess/example-web dev

# demo 2 (study room)
VOICE_CHESS_PORT=9003 VOICE_CHESS_CORS_ORIGINS='["http://127.0.0.1:9002"]' \
  uv run --project examples/server uvicorn voice_chess_example_server.main:app --host 127.0.0.1 --port 9003
pnpm --filter @voice-chess/example-web2 dev

# health check
curl -s http://127.0.0.1:7860/health
```

Findings from a browser session must come with reproducible evidence — the
steps, the console/network error, and ideally a Playwright spec that fails
before the fix. Prefer encoding a stable check in `tests/e2e` over describing a
manual click-through.

## Secrets

- Secrets are managed with **varlock**. `.env.schema` is committed; `.env` is
  ignored and must never be read into an agent's context. Use `varlock load`,
  never `cat .env`.
- The `betterleaks` prek hook scans every commit. Do not bypass it.
- No credentials, tokens or keys in source, tests, fixtures or commit messages.

## Commits

- Conventional Commits: `type(scope): description`. Enforced at commit-msg by
  prek and in CI by `.github/workflows/conventional-commits.yml`.
- **No AI co-authorship or attribution trailers.** No `Co-authored-by: Claude`,
  no "Generated with". Commit metadata stays human-accountable; enforced by the
  `no-ai-coauthorship` hook and `.github/workflows/commit-policy.yml`.
- Explain *why* in the body. The diff already shows what changed.
- Never commit `.claude/`, `.serena/`, `.agents/skills/`, `team.json` or
  `.orquestalite/` — all local state.

## Generated and derived files

- `.agents/skills/` is derived from `skills-lock.json`. Change it with
  `npx skills add`, never by hand-editing either side.
- `.agents/rules/` and `.agents/snippets/` are the shared house standards.
  They are excluded from ruff and are reference material, not project code.
- `uv.lock` and `pnpm-lock.yaml` are committed. Do not regenerate them as a
  side effect of unrelated work.

## Known debt — do not treat as green

These house hooks are configured but deliberately disabled because they are red
against `main` today. If you are working nearby, fixing them is welcome; do not
silently enable one and leave the build broken:

- `pyrefly` — 10 `Literal` narrowing errors (str flowing into `Color`,
  `PromotionPiece`, `ConversationMessageRole`, `ToolCallStatus`).
- `ast-grep` — 65 findings, mostly boundary functions returning raw dicts.
- `complexipy` — `SessionManager.handle_command` (22) and `run_demo_prompt`
  (17) exceed the 15 ceiling.
- `file-size-guard` — `services/orchestrator.py` is ~1900 lines against a
  700-line limit; `session_manager.py` and `tests/test_orchestrator.py` also
  exceed it.
- `jscpd` — 11.1% duplication against a 1% threshold.
- `deptry` — crashes on the workspace root, which has no `[project]` table.
