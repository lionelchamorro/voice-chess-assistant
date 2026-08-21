"""Classify a move the coach spoke against the board it was spoken into.

The question this exists to answer is not "did the board end up wrong" but
"was the coach's mouth ahead of the board, and by how far". So every spoken
move is classified against the position the board was actually in at the
moment the marker fired, and tagged with how many plies deep into a
hypothetical line the voice already was.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import chess

# Mirrors BotOrchestrator._RESYNC_LOOKAHEAD_PLIES (services/orchestrator.py:395):
# how far ahead of the cursor a narrated move still counts as the model having
# skipped plies rather than having left the game entirely.
RESYNC_LOOKAHEAD_PLIES = 8

SpokenMoveKind = Literal["on_plan", "skip_ahead", "already_shown", "off_tree", "illegal"]

#: The classification this whole harness exists to count.
ILLEGAL: SpokenMoveKind = "illegal"


@dataclass(frozen=True, slots=True)
class PlannedMove:
    """One move of the loaded game, in both notations the markers accept.

    Both are needed because `[[next Nf3]]` and `[[next g1f3]]` are equally
    valid emissions, and production compares against both
    (services/orchestrator.py:430).
    """

    san: str
    uci: str


@dataclass(frozen=True, slots=True)
class SpokenMove:
    """One move the coach named out loud, and how it related to the board."""

    completion_index: int
    verb: str
    spoken: str
    kind: SpokenMoveKind
    hypothetical_depth: int
    fen_before: str
    review_ply: int
    resolved_uci: str | None

    @property
    def is_illegal(self) -> bool:
        return self.kind == ILLEGAL

    @property
    def is_downstream(self) -> bool:
        """True when the voice was already inside a hypothetical line.

        This is the split [issue #7] turns on: a legal-move list injected for
        the current position can only constrain a move spoken *at* that
        position, never one spoken three plies into a line that does not exist
        on the board yet.
        """

        return self.hypothetical_depth > 0


def resolve_move(board: chess.Board, spoken: str) -> chess.Move | None:
    """The move the coach named, or None when it cannot be played here.

    Accepts SAN or UCI because the marker contract accepts both
    (`[[move e2e4]]` and `[[move Nf3]]` are equally legal emissions).
    """

    text = spoken.strip()
    if not text:
        return None
    try:
        return board.parse_san(text)
    except (
        chess.InvalidMoveError,
        chess.IllegalMoveError,
        chess.AmbiguousMoveError,
        ValueError,
    ):
        pass
    try:
        candidate = chess.Move.from_uci(text.lower())
    except ValueError:
        return None
    return candidate if candidate in board.legal_moves else None


def _normalize(san: str) -> str:
    """Strip the decorations that carry no move identity."""

    return san.strip().replace("!", "").replace("?", "").replace("+", "").replace("#", "")


def classify(
    *,
    completion_index: int,
    verb: str,
    spoken: str,
    fen: str,
    mainline: list[PlannedMove],
    review_ply: int,
    hypothetical_depth: int,
    last_move_san: str | None = None,
) -> SpokenMove:
    """Classify one spoken move against the live board and the loaded game."""

    board = chess.Board(fen)
    common = {
        "completion_index": completion_index,
        "verb": verb,
        "spoken": spoken,
        "fen_before": fen,
        "review_ply": review_ply,
        "hypothetical_depth": hypothetical_depth,
    }
    target = _normalize(spoken)

    # Tested before legality, and deliberately so. Models routinely re-narrate
    # the move already on the board — production special-cases exactly this at
    # services/orchestrator.py:470-489 — and that move is usually *not* legal a
    # second time. Scoring it illegal would inflate the headline number with
    # the one case where the coach's words and the board actually agree.
    if last_move_san is not None and _normalize(last_move_san) == target:
        return SpokenMove(kind="already_shown", resolved_uci=None, **common)

    move = resolve_move(board, spoken)
    if move is None:
        return SpokenMove(kind=ILLEGAL, resolved_uci=None, **common)

    def names(planned: PlannedMove) -> bool:
        return _normalize(planned.san) == target or planned.uci == move.uci()

    kind: SpokenMoveKind = "off_tree"
    if hypothetical_depth == 0:
        ahead = mainline[review_ply : review_ply + RESYNC_LOOKAHEAD_PLIES]
        if ahead and names(ahead[0]):
            kind = "on_plan"
        elif any(_normalize(planned.san) == target for planned in ahead[1:]):
            kind = "skip_ahead"

    return SpokenMove(kind=kind, resolved_uci=move.uci(), **common)
