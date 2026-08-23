"""Declarative tool definitions for the coach, as plain data.

The live pipeline turns these into pipecat `FunctionSchema` objects; offline
harnesses turn them into whatever their own LLM client expects. Keeping the
definitions as data rather than as pipecat objects is what lets both consumers
describe the *same* tools to the model — a harness that measures the coach has
to show it the tools it really has, or it measures a different coach.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

# Tools that visibly change the board and therefore synchronize with speech.
PACED_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "load_position",
        "load_pgn",
        "make_move",
        "reset_board",
        "undo_move",
        "set_highlight",
        "set_highlights",
        "clear_highlights",
        "set_annotations",
        "show_next_move",
        "show_previous_move",
        "go_to_move",
        "return_to_live",
        "play_variation_move",
        "undo_variation_move",
        "end_variation",
    }
)

SAY_PROPERTY: Mapping[str, str] = {
    "type": "string",
    "description": (
        "One short spoken sentence about the chess idea, said aloud exactly as "
        "this appears on the board. Plain spoken words only — NEVER put "
        "[[...]] markers inside say, and never both call this tool and write "
        "a marker for the same move."
    ),
}

_SQUARE_FROM: Mapping[str, str] = {"type": "string", "description": "From square like e2."}
_SQUARE_TO: Mapping[str, str] = {"type": "string", "description": "To square like e4."}
_PROMOTION: Mapping[str, Any] = {
    "type": "string",
    "enum": ["queen", "rook", "bishop", "knight"],
    "description": "Promotion piece when needed.",
}
_HIGHLIGHT_PROPERTIES: Mapping[str, Any] = {
    "squares": {
        "type": "array",
        "items": {"type": "string"},
        "description": "Squares to highlight.",
    },
    "color": {
        "type": "string",
        "enum": ["green", "yellow", "red", "blue"],
        "description": "Highlight color.",
    },
    "label": {"type": "string", "description": "Optional label."},
}


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """One tool as offered to the model, independent of any LLM client."""

    name: str
    description: str
    properties: Mapping[str, Any]
    required: tuple[str, ...]


_BASE_DEFINITIONS: tuple[ToolDefinition, ...] = (
    ToolDefinition(
        name="get_board_state",
        description="Return the current board state, turn, FEN, PGN and move history.",
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="load_position",
        description="Replace the current board with a FEN position.",
        properties={"fen": {"type": "string", "description": "A valid FEN string."}},
        required=("fen",),
    ),
    ToolDefinition(
        name="load_pgn",
        description="Load a PGN and optionally jump to a specific ply.",
        properties={
            "pgn": {"type": "string", "description": "A valid PGN string."},
            "start_ply": {
                "type": "integer",
                "description": "Optional ply to review from after loading the PGN.",
            },
        },
        required=("pgn",),
    ),
    ToolDefinition(
        name="make_move",
        description=(
            "Play one legal move on the live board. Give coordinate squares "
            "or SAN. Call once per move, right after announcing it out loud."
        ),
        properties={
            "from_square": _SQUARE_FROM,
            "to_square": _SQUARE_TO,
            "san": {
                "type": "string",
                "description": (
                    "The move in standard algebraic notation, like Nf3 or O-O. "
                    "Alternative to coordinates."
                ),
            },
            "promotion": _PROMOTION,
        },
        required=(),
    ),
    ToolDefinition(
        name="reset_board",
        description="Reset the board to the default initial position.",
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="undo_move",
        description="Undo the latest live move on the board.",
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="set_highlight",
        description="Highlight one or more squares on the board.",
        properties=_HIGHLIGHT_PROPERTIES,
        required=("squares", "color"),
    ),
    ToolDefinition(
        name="set_highlights",
        description="Highlight one or more squares on the board.",
        properties=_HIGHLIGHT_PROPERTIES,
        required=("squares", "color"),
    ),
    ToolDefinition(
        name="clear_highlights",
        description="Clear all highlights from the board.",
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="set_annotations",
        description="Add board annotations such as comments, arrows or circles.",
        properties={
            "annotations": {
                "type": "array",
                "items": {"type": "object"},
                "description": "Annotation payloads.",
            }
        },
        required=("annotations",),
    ),
    ToolDefinition(
        name="analyze_position",
        description=(
            "Run a chess engine on the current board position to get the "
            "objectively best move and evaluation. Use this before proposing a "
            "strong move or judging who stands better; never guess engine-level "
            "analysis yourself."
        ),
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="evaluate_move",
        description=(
            "Fast engine verdict (~a quarter second) for ONE concrete move in "
            "the position currently on the board: evaluation, best "
            "alternative, centipawn loss and a verdict (excelente/buena/"
            "imprecisión/error/blunder). Use it while reviewing a game to "
            "judge the move you are about to comment, or when the student "
            "asks about a specific move. For a full position assessment use "
            "analyze_position instead."
        ),
        properties={
            "san": {
                "type": "string",
                "description": "The move to judge, in SAN like Nf3 (or UCI like g1f3).",
            },
            "from_square": _SQUARE_FROM,
            "to_square": _SQUARE_TO,
        },
        required=(),
    ),
    ToolDefinition(
        name="show_next_move",
        description=(
            "Advance the reviewed game by exactly one move so the student sees "
            "it played on the board — both sides advance this way. Use after "
            "load_pgn to walk through a game move by move; announce the move's "
            "idea out loud first, then call this once."
        ),
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="show_previous_move",
        description="Step the reviewed game one move backwards on the board.",
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="go_to_move",
        description=(
            "Jump the review to a specific ply (half-move). Ply 0 shows the "
            "starting position; ply 2 is after Black's first move."
        ),
        properties={"ply": {"type": "integer", "description": "Target ply, starting at 0."}},
        required=("ply",),
    ),
    ToolDefinition(
        name="return_to_live",
        description="Leave review mode and show the live game position again.",
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="play_variation_move",
        description=(
            "While reviewing a game, play a hypothetical sideline move on the "
            "board without changing the recorded game. Call once per move; you "
            "may move for both sides to walk a whole line. Use end_variation "
            "to return to the game."
        ),
        properties={
            "from_square": _SQUARE_FROM,
            "to_square": _SQUARE_TO,
            "san": {
                "type": "string",
                "description": (
                    "The move in standard algebraic notation, like Nf3. Alternative to coordinates."
                ),
            },
            "promotion": _PROMOTION,
        },
        required=(),
    ),
    ToolDefinition(
        name="undo_variation_move",
        description=(
            "Take back the latest sideline move without leaving the "
            "sideline. Use it to step backwards inside a variation you "
            "are exploring; end_variation drops the whole sideline."
        ),
        properties={},
        required=(),
    ),
    ToolDefinition(
        name="end_variation",
        description=(
            "Remove the sideline from the board and return to the reviewed game position."
        ),
        properties={},
        required=(),
    ),
)


def _with_say(definition: ToolDefinition) -> ToolDefinition:
    """Add the `say` property to a board-changing tool.

    Every board-changing tool accepts `say`: the narration travels with the
    tool call, so the server can speak it and hold the move until the audio
    lands — regardless of whether the model streamed text.
    """

    if definition.name not in PACED_TOOL_NAMES:
        return definition
    return ToolDefinition(
        name=definition.name,
        description=definition.description,
        properties={**definition.properties, "say": dict(SAY_PROPERTY)},
        required=definition.required,
    )


TOOL_DEFINITIONS: tuple[ToolDefinition, ...] = tuple(
    _with_say(definition) for definition in _BASE_DEFINITIONS
)
