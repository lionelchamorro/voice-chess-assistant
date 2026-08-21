"""CLI for the groundedness measurement."""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

import typer
from openai import AsyncOpenAI
from voice_chess_server.core.config import Settings

from voice_chess_testkit.groundedness.coach import CoachRunner, read_chapters
from voice_chess_testkit.groundedness.report import build_report, render

app = typer.Typer(add_completion=False, help="Measure how grounded the coach's spoken moves are.")


async def _measure(
    pgn: Path, chapters: list[int], max_completions: int, repeats: int, env_file: Path
) -> tuple[str, list[dict[str, Any]]]:
    settings = Settings(_env_file=str(env_file))
    if not settings.openai_api_key:
        raise typer.BadParameter(f"No VOICE_CHESS_OPENAI_API_KEY found via {env_file}.")
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    games = read_chapters(pgn)
    results = []
    for chapter_index in chapters:
        if chapter_index >= len(games):
            typer.echo(f"skipping chapter {chapter_index}: only {len(games)} in the file")
            continue
        game = games[chapter_index]
        label = game.headers.get("Event", f"chapter {chapter_index}")
        for repeat in range(repeats):
            runner = CoachRunner(settings, client, session_id=f"ch{chapter_index}-r{repeat}")
            result = await runner.run(game, f"{label} #{repeat}", max_completions)
            typer.echo(
                f"  {label} run {repeat + 1}/{repeats}: "
                f"{len(result.spoken_moves)} spoken moves, "
                f"{sum(m.is_illegal for m in result.spoken_moves)} illegal, "
                f"stopped={result.stopped_because}"
            )
            results.append(result)
    report = build_report(results)
    return render(report), [asdict(result) for result in results]


@app.command()
def measure(
    pgn: Annotated[Path, typer.Option(help="Study PGN to review.")],
    chapter: Annotated[list[int], typer.Option(help="Chapter indices (0-based).")] = [1],  # noqa: B006
    max_completions: Annotated[int, typer.Option(help="LLM calls per run.")] = 25,
    repeats: Annotated[int, typer.Option(help="Runs per chapter; the coach is stochastic.")] = 1,
    out: Annotated[Path | None, typer.Option(help="Write raw per-run JSON here.")] = None,
    env_file: Annotated[
        Path, typer.Option(help="Env file holding VOICE_CHESS_OPENAI_API_KEY.")
    ] = Path("examples/server/.env"),
) -> None:
    """Run the coach over a chapter and count the moves it spoke."""

    summary, raw = asyncio.run(_measure(pgn, list(chapter), max_completions, repeats, env_file))
    typer.echo("")
    typer.echo(summary)
    if out is not None:
        out.write_text(json.dumps(raw, default=str, indent=2), encoding="utf-8")
        typer.echo(f"\nraw runs written to {out}")


if __name__ == "__main__":
    app()
