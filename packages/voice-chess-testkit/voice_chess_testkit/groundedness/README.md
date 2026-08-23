# Groundedness harness

Counts the moves the coach *says* and checks each one against the board it was
said into. Built for
[issue #14](https://github.com/lionelchamorro/voice-chess-assistant/issues/14),
which blocks the guard-payload decision in
[issue #7](https://github.com/lionelchamorro/voice-chess-assistant/issues/7).

## Why it needs no audio

The board markers (`[[next Nf3]]`, `[[var e4]]`, …) travel in the LLM's **text**
stream, not in the synthesized speech. So the whole measurement runs with no
transport, no STT and no TTS — only the LLM call is real.

## Run it

```bash
uv run python -m voice_chess_testkit.groundedness.cli \
  --pgn tests/e2e/fixtures/gulko-study.pgn \
  --chapter 1 --max-completions 10 --repeats 2 \
  --out .tmp/logs/groundedness/run.json
```

The sample study is the same fixture the e2e suite already drives, so the baseline is
reproducible from a clean checkout with no extra data file.

`--chapter` is 0-based and repeatable. Chapter 0 of the sample study is a
legitimate zero-move stub and is reported as `empty_chapter`. The API key is
read from `--env-file` (default `examples/server/.env`) as
`VOICE_CHESS_OPENAI_API_KEY`.

Roughly $0.02 per chapter run on `gpt-5-mini`. Pass `--repeats` above 1 because
the coach is stochastic and a single run does not give a stable rate.

## What it measures

Every spoken move is classified against the position the board was actually in
at the moment its marker fired:

| kind            | meaning |
| --------------- | ------- |
| `on_plan`       | the game's expected next move |
| `skip_ahead`    | a real move from further down the game — plies were skipped |
| `already_shown` | the move already on the board, re-narrated |
| `off_tree`      | legal here, but the game never plays it — an improvisation |
| `illegal`       | **not playable here at all** — the number this exists to count |

Each illegal move is also tagged with `hypothetical_depth`: how many plies deep
into a hypothetical line the voice already was. That split is the finding issue
#7 turns on — a legal-move list injected for the current position can only
constrain a move spoken *at* that position.

## Fidelity, and where it stops

Real: the system prompt, the `[Tablero]` board-event prompts, the autocontinue
nudge, the tool schemas, the tool handlers, Stockfish, the marker parser, the
board, and the provider knobs (`parallel_tool_calls=False`,
`reasoning_effort=minimal`, `verbosity=low`).

The context is reproduced **append-only**, matching
`_push_context_message` — nothing is pruned, because pruning would measure a
better-informed coach than the one that ships.

Board semantics are the post-#6 contract: the board follows every legal move
and only an illegal one is refused. A refusal cannot unsay a spoken word, so
refusing only manufactures a board that disagrees with the voice.

Not covered: PDF-sourced lessons and the lesson-plan model of issue #2, neither
of which exists yet. The rate is a baseline for today's PGN review mode.
