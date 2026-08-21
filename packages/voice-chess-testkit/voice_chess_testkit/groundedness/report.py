"""Aggregate coach runs into the numbers the guard-payload decision needs."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from voice_chess_testkit.groundedness.coach import RunResult

#: Estimate only — override from the CLI when the real card rate is known.
DEFAULT_INPUT_USD_PER_MTOK = 0.25
DEFAULT_OUTPUT_USD_PER_MTOK = 2.00


@dataclass(slots=True)
class Report:
    """What every run together says about the coach's groundedness."""

    runs: int = 0
    completions: int = 0
    tool_completions: int = 0
    spoken_moves: int = 0
    kinds: Counter[str] = field(default_factory=Counter)
    illegal_at_cursor: int = 0
    illegal_downstream: int = 0
    illegal_examples: list[str] = field(default_factory=list)
    board_refusals: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    stops: Counter[str] = field(default_factory=Counter)

    @property
    def illegal(self) -> int:
        return self.kinds["illegal"]

    @property
    def illegal_rate(self) -> float:
        return self.illegal / self.spoken_moves if self.spoken_moves else 0.0

    @property
    def narration_completions(self) -> int:
        return self.completions - self.tool_completions

    @property
    def markers_per_completion(self) -> float:
        turns = self.narration_completions
        return self.spoken_moves / turns if turns else 0.0

    def cost_usd(
        self,
        input_usd_per_mtok: float = DEFAULT_INPUT_USD_PER_MTOK,
        output_usd_per_mtok: float = DEFAULT_OUTPUT_USD_PER_MTOK,
    ) -> float:
        return (
            self.prompt_tokens * input_usd_per_mtok + self.completion_tokens * output_usd_per_mtok
        ) / 1_000_000


def build_report(results: list[RunResult], *, illegal_example_limit: int = 12) -> Report:
    report = Report()
    for result in results:
        report.runs += 1
        report.completions += result.completions
        report.tool_completions += result.tool_completions
        report.prompt_tokens += result.prompt_tokens
        report.completion_tokens += result.completion_tokens
        report.board_refusals += len(result.board_refusals)
        report.stops[result.stopped_because] += 1
        for spoken in result.spoken_moves:
            report.spoken_moves += 1
            report.kinds[spoken.kind] += 1
            if not spoken.is_illegal:
                continue
            if spoken.is_downstream:
                report.illegal_downstream += 1
            else:
                report.illegal_at_cursor += 1
            if len(report.illegal_examples) < illegal_example_limit:
                report.illegal_examples.append(
                    f"[[{spoken.verb} {spoken.spoken}]] depth={spoken.hypothetical_depth} "
                    f"ply={spoken.review_ply} fen={spoken.fen_before}"
                )
    return report


def render(report: Report) -> str:
    """A plain-text summary; the split is the headline, not the total."""

    lines = [
        "coach groundedness — measured, text-only",
        "",
        f"runs                 {report.runs}",
        f"llm completions      {report.completions} "
        f"({report.tool_completions} tool, {report.narration_completions} narration)",
        f"spoken moves         {report.spoken_moves}",
        f"moves per narration  {report.markers_per_completion:.2f}"
        "   <- moves spoken from ONE context snapshot",
        "",
        "classification of every spoken move",
    ]
    for kind in ("on_plan", "skip_ahead", "already_shown", "off_tree", "illegal"):
        count = report.kinds[kind]
        share = count / report.spoken_moves if report.spoken_moves else 0.0
        lines.append(f"  {kind:<14} {count:>5}  {share:6.1%}")
    lines += [
        "",
        f"ILLEGAL SPOKEN MOVES {report.illegal} ({report.illegal_rate:.2%} of spoken moves)",
        f"  at the cursor        {report.illegal_at_cursor:>4}"
        "   <- a legal-move payload for the current position could catch these",
        f"  downstream in a line {report.illegal_downstream:>4}"
        "   <- it could not: that position is not on the board yet",
        "",
        f"board refusals        {report.board_refusals}",
        f"stop reasons          {dict(report.stops)}",
        f"tokens                in={report.prompt_tokens} out={report.completion_tokens}",
        f"estimated cost        ${report.cost_usd():.2f}",
    ]
    if report.illegal_examples:
        lines += ["", "illegal examples"]
        lines += [f"  {example}" for example in report.illegal_examples]
    return "\n".join(lines)
