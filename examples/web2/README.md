# Voice Chess Study Room (demo 2)

Copy of the example web app plus study support: upload a multi-chapter PGN
(e.g. a Lichess study export), pick a chapter, and the coach narrates it on
the board — pausing at logical breaks, opening the study's sidelines with
`[[var …]]`, stepping back inside them with `[[varback]]`, and returning to
the game with `[[endvar]]`.

- Frontend: Vite dev server on port **9002** (`pnpm --filter @voice-chess/example-web2 dev`).
- Backend: the shared example server on port **9003**:

```bash
cd examples/server
VOICE_CHESS_PORT=9003 \
VOICE_CHESS_CORS_ORIGINS='["http://localhost:9002","http://127.0.0.1:9002"]' \
../../.venv/bin/uvicorn voice_chess_example_server.main:app --host 127.0.0.1 --port 9003
```
