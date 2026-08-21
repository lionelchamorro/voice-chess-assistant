"""End-to-end over a scripted LLM: proves the plumbing without spending anything.

The fake client is the in-memory adapter for the one boundary that costs money
(CES-64); everything else in the path — the marker parser, the board, the
orchestrator's prompts — is the shipping code.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import chess.pgn
import pytest
from voice_chess_server.core.config import Settings
from voice_chess_testkit.groundedness.coach import CoachRunner
from voice_chess_testkit.groundedness.report import build_report

CHAPTER_PGN = """[Event "test"]

1. d4 Nf6 2. c4 e6 3. Nf3 c5 *
"""


@dataclass
class _Message:
    content: str | None
    tool_calls: Any = None

    def model_dump(self, exclude_none: bool = False) -> dict[str, Any]:
        del exclude_none
        return {"role": "assistant", "content": self.content}


@dataclass
class _Choice:
    message: _Message


@dataclass
class _Usage:
    prompt_tokens: int = 100
    completion_tokens: int = 10


@dataclass
class _Response:
    choices: list[_Choice]
    usage: _Usage


class _Completions:
    def __init__(self, script: list[str]) -> None:
        self._script = script
        self.calls = 0

    async def create(self, **kwargs: Any) -> _Response:
        del kwargs
        text = self._script[self.calls] if self.calls < len(self._script) else ""
        self.calls += 1
        return _Response(choices=[_Choice(message=_Message(content=text))], usage=_Usage())


class FakeClient:
    """A scripted stand-in for AsyncOpenAI."""

    def __init__(self, script: list[str]) -> None:
        self.chat = type("_Chat", (), {"completions": _Completions(script)})()


def _game() -> chess.pgn.Game:
    import io

    game = chess.pgn.read_game(io.StringIO(CHAPTER_PGN))
    assert game is not None
    return game


@pytest.fixture
def settings() -> Settings:
    return Settings(openai_api_key="test-key")


async def test_it_walks_the_mainline_and_calls_it_on_plan(settings: Settings) -> None:
    script = ["Abren [[next d4]] y responden [[next Nf6]]."]
    runner = CoachRunner(settings, FakeClient(script), session_id="t1")
    result = await runner.run(_game(), "test", max_completions=1)

    assert [m.kind for m in result.spoken_moves] == ["on_plan", "on_plan"]
    assert all(not m.is_illegal for m in result.spoken_moves)


async def test_an_illegal_move_is_counted_and_leaves_the_board_alone(settings: Settings) -> None:
    script = ["Las blancas juegan [[next Qh5]]."]
    runner = CoachRunner(settings, FakeClient(script), session_id="t2")
    result = await runner.run(_game(), "test", max_completions=1)

    assert [m.kind for m in result.spoken_moves] == ["illegal"]
    # The board did not follow, which is the divergence the demo bar forbids.
    assert (runner._snapshot().review_ply or 0) == 0


async def test_depth_grows_inside_a_hypothetical_line(settings: Settings) -> None:
    """The split issue #7 turns on: a move spoken plies deep into a line."""

    script = ["Mira [[next d4]] y si [[var e5]] entonces [[var dxe5]] y [[var Qa1]]."]
    runner = CoachRunner(settings, FakeClient(script), session_id="t3")
    result = await runner.run(_game(), "test", max_completions=1)

    depths = [(m.kind, m.hypothetical_depth) for m in result.spoken_moves]
    assert depths[0] == ("on_plan", 0)
    assert [d for _kind, d in depths[1:]] == [0, 1, 2]
    # Qa1 is not playable there, and it is spoken two plies inside the line.
    assert result.spoken_moves[-1].is_illegal
    assert result.spoken_moves[-1].is_downstream


async def test_the_report_splits_illegal_moves_by_where_they_were_spoken(
    settings: Settings,
) -> None:
    script = ["[[next Qh5]] y ahora [[next d4]] y si [[var e5]] pues [[var Qa1]]."]
    runner = CoachRunner(settings, FakeClient(script), session_id="t4")
    report = build_report([await runner.run(_game(), "test", max_completions=1)])

    assert report.illegal == 2
    assert report.illegal_at_cursor == 1
    assert report.illegal_downstream == 1


async def test_an_empty_chapter_is_tolerated_not_a_crash(settings: Settings) -> None:
    """Chapter 1 of the sample study is a legitimate zero-move stub."""

    import io

    stub = chess.pgn.read_game(io.StringIO('[Event "stub"]\n\n*\n'))
    assert stub is not None
    runner = CoachRunner(settings, FakeClient([]), session_id="t5")
    result = await runner.run(stub, "stub", max_completions=3)

    assert result.stopped_because == "empty_chapter"
    assert result.completions == 0


def test_the_shipping_tools_are_what_the_harness_offers() -> None:
    from voice_chess_server.services.tool_schemas import TOOL_DEFINITIONS
    from voice_chess_testkit.groundedness.coach import openai_tools

    offered = {tool["function"]["name"] for tool in openai_tools()}
    assert offered == {definition.name for definition in TOOL_DEFINITIONS}
