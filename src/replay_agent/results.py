"""Make the results table of the experiment from its run log, and from nothing else.

Run on the Mac: uv run python -m replay_agent.results results/experiment.jsonl
"""

import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from statistics import mean, median

from replay_agent.run_log import RunRecord, load_records

COLUMNS: tuple[str, ...] = (
    "Screen",
    "Approach",
    "Runs",
    "Entered",
    "Safe stops",
    "Saved but not finished",
    "Wrong entries",
    "Unknown",
    "Seconds when entered",
    "Seconds when not entered",
    "Rate-limit seconds, all runs",
    "Model calls per run",
    "Cost per run",
)


def make_report(records: list[RunRecord]) -> str:
    """Return the table, and below it why each run that entered nothing had stopped."""
    groups: dict[tuple[str, str], list[RunRecord]] = {}
    for record in records:
        groups.setdefault((record.screen, record.approach), []).append(record)
    rows: list[tuple[str, ...]] = [COLUMNS, ("---",) * len(COLUMNS)]
    rows += [(*name, *_measure(group)) for name, group in groups.items()]
    lines: list[str] = [f"| {' | '.join(row)} |" for row in rows]
    lines += ["", "Seconds are the median, with the fastest and slowest run in brackets, and"]
    lines += ["without the time spent waiting for a rate limit.", "", "Runs that did not succeed:"]
    lines += _describe_failures(groups)
    return "\n".join(lines)


def _measure(group: list[RunRecord]) -> tuple[str, ...]:
    """Return the cells of one row, after the screen and the approach."""
    entered: list[RunRecord] = [record for record in group if record.success]
    failed: list[RunRecord] = [record for record in group if not record.success]
    known: list[RunRecord] = [record for record in failed if record.wrong_entries is not None]
    # Stopping is what a run should do when it is unsure. It is not the same as a wrong entry.
    # A run that saved the bill first, or whose screen or book could not be read, is neither.
    saved: int = sum(record.is_result_saved for record in failed)
    safe_stops: int = sum(
        record.wrong_entries == 0 for record in failed if not record.is_result_saved
    )
    cost: Decimal = sum((record.cost_dollars for record in group), Decimal("0")) / len(group)
    return (
        str(len(group)),
        str(len(entered)),
        str(safe_stops),
        str(saved),
        str(sum(record.wrong_entries or 0 for record in group)),
        str(len(failed) - len(known)),
        # Apart, because a run that stops early is not a fast one.
        _describe_seconds(entered),
        _describe_seconds(known),
        f"{sum(record.rate_limit_seconds for record in group):.1f}",
        f"{mean(record.model_calls for record in group):.1f}",
        f"${cost:.5f}",
    )


def _describe_seconds(group: list[RunRecord]) -> str:
    """Return the middle, the shortest and the longest time, or a dash without any run."""
    if not group:
        return "-"
    seconds: list[float] = [record.seconds - record.rate_limit_seconds for record in group]
    return f"{median(seconds):.1f} ({min(seconds):.1f} to {max(seconds):.1f})"


def _describe_failures(groups: dict[tuple[str, str], list[RunRecord]]) -> list[str]:
    """Return one line for every different reason, with how often it happened."""
    lines: list[str] = []
    for (screen, approach), group in groups.items():
        reasons: Counter[str] = Counter(
            " ".join(record.stop_reason.split()) for record in group if not record.success
        )
        lines += [f"- {screen}, {approach}, {count}x: {why}" for why, count in reasons.items()]
    return lines or ["- none"]


if __name__ == "__main__":
    print(make_report(load_records(Path(sys.argv[1]))))
