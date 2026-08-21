"""Drive the real coach over a loaded game, text-only, and record what it says.

Fidelity is the whole point of this module: the system prompt, the board-event
prompts, the tool schemas, the tool handlers and the board itself are all the
shipping ones. What is replaced is only the parts that carry audio — the
transport, the STT and the TTS — because the board markers live in the LLM's
text stream, not in the synthesized speech.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import chess
import chess.pgn
from voice_chess_server.core.config import Settings
from voice_chess_server.services.narration import StreamMarkerParser, parse_action_spec
from voice_chess_server.services.orchestrator import BotOrchestrator
from voice_chess_server.services.session_manager import SessionManager
from voice_chess_server.services.tool_schemas import TOOL_DEFINITIONS

from voice_chess_testkit.groundedness.classify import PlannedMove, SpokenMove, classify

#: Marker verbs that name a move, and therefore put a move in the coach's mouth.
MOVE_VERBS = frozenset({"move", "next", "var", "play"})
#: Marker verbs that only navigate, and so change the position later moves land in.
NAV_VERBS = frozenset({"prev", "goto", "varback", "endvar", "reset"})

_TOOL_RESULT_CHAR_BUDGET = 4000


def _bare_san(san: str) -> str:
    return san.strip().replace("!", "").replace("?", "").replace("+", "").replace("#", "")


@dataclass(slots=True)
class RunResult:
    """Everything one chapter run produced."""

    chapter: str
    mainline_plies: int
    completions: int = 0
    tool_completions: int = 0
    spoken_moves: list[SpokenMove] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    board_refusals: list[str] = field(default_factory=list)
    stopped_because: str = "unknown"
    transcript: list[str] = field(default_factory=list)

    @property
    def narration_completions(self) -> int:
        """Completions that carried narration rather than a tool call."""

        return self.completions - self.tool_completions

    @property
    def markers_per_completion(self) -> float:
        turns = self.narration_completions
        return len(self.spoken_moves) / turns if turns else 0.0


@dataclass(slots=True)
class _ToolParams:
    """The shape BotOrchestrator's tool handlers expect from pipecat."""

    arguments: dict[str, Any]
    result: dict[str, Any] | None = None

    async def result_callback(self, payload: dict[str, Any]) -> None:
        self.result = payload


def openai_tools() -> list[dict[str, Any]]:
    """The shipping tool definitions, in OpenAI's wire format."""

    return [
        {
            "type": "function",
            "function": {
                "name": definition.name,
                "description": definition.description,
                "parameters": {
                    "type": "object",
                    "properties": dict(definition.properties),
                    "required": list(definition.required),
                },
            },
        }
        for definition in TOOL_DEFINITIONS
    ]


def read_chapters(pgn_path: Path) -> list[chess.pgn.Game]:
    """Every game in a multi-chapter PGN.

    `chess.pgn.read_game` returns one game per call; a study export is a
    concatenation of them, and chapter 1 is frequently a zero-move stub.
    """

    chapters: list[chess.pgn.Game] = []
    with pgn_path.open(encoding="utf-8") as handle:
        while (game := chess.pgn.read_game(handle)) is not None:
            chapters.append(game)
    return chapters


def mainline_moves(game: chess.pgn.Game) -> list[PlannedMove]:
    """The chapter's mainline, which is what the coach is meant to narrate."""

    board = game.board()
    planned: list[PlannedMove] = []
    for move in game.mainline_moves():
        planned.append(PlannedMove(san=board.san(move), uci=move.uci()))
        board.push(move)
    return planned


class CoachRunner:
    """One text-only coaching session over one chapter."""

    def __init__(self, settings: Settings, client: Any, session_id: str = "harness") -> None:
        self._settings = settings
        self._client = client
        self._session_id = session_id
        self._session_manager = SessionManager()
        self._orchestrator = BotOrchestrator(settings, self._session_manager)
        self._captured: list[str] = []
        self._mainline: list[PlannedMove] = []
        # The orchestrator builds the real [Tablero] prompt text but pushes it
        # into a pipeline that does not exist here. Intercepting the push keeps
        # the wording authentic without needing a transport.
        self._orchestrator._push_context_message = self._capture  # type: ignore[method-assign]

    async def _capture(self, session_id: str, content: str, run_llm: bool = True) -> bool:
        del session_id, run_llm
        self._captured.append(content)
        return True

    def _snapshot(self) -> Any:
        return self._session_manager.get_board_state(self._session_id)

    async def _call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Run a tool through the shipping handler, or report it unknown."""

        factory = getattr(self._orchestrator, f"_tool_{name}", None)
        if factory is None and name == "set_highlight":
            factory = self._orchestrator._tool_set_highlights
        if factory is None:
            return {"error": {"code": "unknown_tool", "message": f"No tool named {name}."}}
        params = _ToolParams(arguments=arguments)
        await factory(self._session_id)(params)
        return params.result or {}

    def _skip_target(self, spoken: str, from_ply: int) -> int | None:
        """The ply the board lands on when the coach skipped ahead to `spoken`."""

        target = _bare_san(spoken)
        for offset, planned in enumerate(self._mainline[from_ply:]):
            if _bare_san(planned.san) == target:
                return from_ply + offset + 1
        return None

    async def _apply(
        self, verb: str, argument: str, completion_index: int, result: RunResult
    ) -> SpokenMove:
        """Classify one spoken move, then move the board to match it.

        The board follows every legal move, which is the post-#6 contract: a
        refusal cannot unsay a word that has already been spoken, so refusing
        only manufactures a board that disagrees with the voice.
        """

        snapshot = self._snapshot()
        review_ply = snapshot.review_ply or 0
        spoken = classify(
            completion_index=completion_index,
            verb=verb,
            spoken=argument,
            fen=snapshot.fen,
            mainline=self._mainline,
            review_ply=review_ply,
            hypothetical_depth=len(snapshot.variation),
            last_move_san=snapshot.last_move.san if snapshot.last_move else None,
        )
        if spoken.kind in {"illegal", "already_shown"}:
            return spoken

        try:
            if spoken.kind == "on_plan":
                await self._session_manager.agent_review_step(self._session_id, 1)
            elif spoken.kind == "skip_ahead":
                target = self._skip_target(argument, review_ply)
                if target is not None:
                    await self._session_manager.agent_go_to_ply(self._session_id, target)
            else:
                await self._session_manager.agent_play_variation_move(
                    self._session_id, san=argument.strip()
                )
        except Exception as exc:
            # The board refusing is data, not an error: it is the divergence
            # between voice and board this harness exists to count.
            result.board_refusals.append(f"{verb} {argument}: {exc}")
        return spoken

    async def _navigate(self, verb: str, args: list[str], result: RunResult) -> None:
        """Apply a non-move marker, which repositions where later moves land."""

        try:
            if verb == "prev":
                await self._session_manager.agent_review_step(self._session_id, -1)
            elif verb == "goto" and args:
                await self._session_manager.agent_go_to_ply(self._session_id, int(args[0]))
            elif verb == "varback":
                await self._session_manager.agent_undo_variation_move(self._session_id)
            elif verb == "endvar":
                await self._session_manager.agent_end_variation(self._session_id)
            elif verb == "reset":
                await self._session_manager.agent_reset(self._session_id)
        except Exception as exc:
            result.board_refusals.append(f"{verb} {' '.join(args)}: {exc}")

    async def _open_session(self, game: chess.pgn.Game) -> list[dict[str, Any]]:
        """Load the chapter and build the opening context, append-only."""

        pgn_text = str(game)
        await self._session_manager.agent_load_pgn(self._session_id, pgn_text, start_ply=0)
        self._captured.clear()
        await self._orchestrator.notify_board_event(
            self._session_id, "load_pgn", {"pgn": pgn_text, "start_ply": 0}
        )
        # The real context is append-only: _push_context_message appends and
        # nothing ever prunes, so a stale note stays in front of the model for
        # the rest of the session. Reproducing that is not optional — pruning
        # here would measure a better-informed coach than the one that ships.
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self._settings.system_prompt}
        ]
        messages += [{"role": "user", "content": text} for text in self._captured]
        return messages

    async def _serve_tool_calls(self, calls: Any, messages: list[dict[str, Any]]) -> None:
        for call in calls:
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {}
            payload = await self._call_tool(call.function.name, arguments)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(payload, default=str)[:_TOOL_RESULT_CHAR_BUDGET],
                }
            )

    async def _complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]], result: RunResult
    ) -> Any:
        """One LLM call with the shipping provider knobs, accounted for."""

        response = await self._client.chat.completions.create(
            model=self._settings.llm_model,
            messages=messages,
            tools=tools,
            # The shipping provider knobs, straight from the orchestrator:
            # parallel_tool_calls=False plus the GPT-5 low-latency pair
            # (reasoning_effort=minimal, verbosity=low). Measuring without them
            # would measure a model that thinks harder than the one in front of
            # the student.
            **self._orchestrator._llm_extra_params(),
        )
        result.completions += 1
        if response.usage is not None:
            result.prompt_tokens += response.usage.prompt_tokens
            result.completion_tokens += response.usage.completion_tokens
        return response.choices[0].message

    async def _consume_markers(self, text: str, result: RunResult) -> int:
        """Fire every marker in one completion; return how many named a move."""

        parser = StreamMarkerParser()
        _clean, cues = parser.feed(text)
        parser.flush()

        moves = 0
        for cue in cues:
            action = parse_action_spec(cue.spec)
            if action is None:
                continue
            if action.verb in MOVE_VERBS and action.args:
                spoken = await self._apply(
                    action.verb, " ".join(action.args), result.narration_completions, result
                )
                result.spoken_moves.append(spoken)
                moves += 1
            elif action.verb in NAV_VERBS:
                await self._navigate(action.verb, action.args, result)
        return moves

    def _stop_reason(self, stalls: int) -> str | None:
        """Why this run should end now, or None to keep coaching."""

        if (self._snapshot().review_ply or 0) >= len(self._mainline):
            return "chapter_finished"
        if stalls > self._settings.review_autocontinue_max_stalls:
            return "stalled"
        return None

    async def run(
        self, game: chess.pgn.Game, chapter_label: str, max_completions: int
    ) -> RunResult:
        self._mainline = mainline_moves(game)
        result = RunResult(chapter=chapter_label, mainline_plies=len(self._mainline))
        if not self._mainline:
            result.stopped_because = "empty_chapter"
            return result

        messages = await self._open_session(game)
        tools = openai_tools()
        stalls = 0
        # The cap counts narration turns; tool round trips get their own,
        # larger budget so a chatty tool user is not mistaken for a silent one.
        tool_budget = max_completions * 4

        while result.narration_completions < max_completions:
            if result.tool_completions >= tool_budget:
                result.stopped_because = "tool_budget"
                return result

            choice = await self._complete(messages, tools, result)
            messages.append(choice.model_dump(exclude_none=True))

            if choice.tool_calls:
                result.tool_completions += 1
                await self._serve_tool_calls(choice.tool_calls, messages)
                continue

            text = choice.content or ""
            result.transcript.append(text)
            moves_this_turn = await self._consume_markers(text, result)

            stalls = stalls + 1 if moves_this_turn == 0 else 0
            reason = self._stop_reason(stalls)
            if reason is not None:
                result.stopped_because = reason
                return result

            # The shipping autocontinue nudge, verbatim: when the coach goes
            # quiet mid-review and the student stays silent, the server tells
            # it to carry on.
            nudge = self._orchestrator.review_continue_prompt(self._session_id)
            if nudge is not None:
                messages.append({"role": "user", "content": nudge})

        result.stopped_because = "max_completions"
        return result
