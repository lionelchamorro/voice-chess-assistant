"""The classifier decides the headline number, so its edges are pinned here."""

from __future__ import annotations

import chess
from voice_chess_testkit.groundedness.classify import PlannedMove, classify, resolve_move


def _plan(*sans: str) -> list[PlannedMove]:
    board = chess.Board()
    planned: list[PlannedMove] = []
    for san in sans:
        move = board.parse_san(san)
        planned.append(PlannedMove(san=san, uci=move.uci()))
        board.push(move)
    return planned


# 1.d4 Nf6 2.c4 e6 3.Nf3 c5 — the opening of the study's second chapter.
MAINLINE = _plan("d4", "Nf6", "c4", "e6", "Nf3", "c5")
START = chess.STARTING_FEN


def _classify(spoken: str, **overrides: object):
    kwargs: dict[str, object] = {
        "completion_index": 1,
        "verb": "next",
        "spoken": spoken,
        "fen": START,
        "mainline": MAINLINE,
        "review_ply": 0,
        "hypothetical_depth": 0,
    }
    kwargs.update(overrides)
    return classify(**kwargs)  # type: ignore[arg-type]


def test_the_expected_next_move_is_on_plan() -> None:
    assert _classify("d4").kind == "on_plan"


def test_a_move_further_down_the_game_is_a_skip_not_an_invention() -> None:
    # c4 is the game's third ply; naming it at ply 0 means plies were skipped.
    assert _classify("c4").kind == "skip_ahead"


def test_a_legal_move_the_game_never_plays_is_off_tree() -> None:
    assert _classify("e4").kind == "off_tree"


def test_a_move_that_cannot_be_played_here_is_illegal() -> None:
    assert _classify("Qh5").kind == "illegal"


def test_gibberish_is_illegal_not_a_crash() -> None:
    assert _classify("banana").kind == "illegal"


def test_uci_is_accepted_because_the_marker_contract_accepts_it() -> None:
    assert _classify("d2d4").kind == "on_plan"


def test_renarrating_the_move_on_the_board_is_not_counted_illegal() -> None:
    """The regression that would have inflated the whole measurement.

    Models routinely re-narrate the move already shown, and that move is
    usually not legal a second time. Production treats it as benign
    (services/orchestrator.py:470-489) and so must this.
    """

    board = chess.Board()
    board.push_san("d4")
    board.push_san("Nf6")
    # Nf6 cannot be played again from here...
    assert resolve_move(chess.Board(board.fen()), "Nf6") is None
    # ...but naming it is a re-narration, not an illegal move spoken.
    spoken = _classify("Nf6", fen=board.fen(), review_ply=2, last_move_san="Nf6")
    assert spoken.kind == "already_shown"
    assert not spoken.is_illegal


def test_inside_a_hypothetical_nothing_counts_as_on_plan() -> None:
    """Off the board's mainline path, the game's next move is not "the plan"."""

    spoken = _classify("d4", hypothetical_depth=2)
    assert spoken.kind == "off_tree"
    assert spoken.is_downstream


def test_depth_zero_is_not_downstream() -> None:
    assert not _classify("e4").is_downstream
