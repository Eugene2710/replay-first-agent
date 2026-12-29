"""Check the results table with made-up records."""

from decimal import Decimal
from pathlib import Path
from typing import Any

from replay_agent.results import make_report
from replay_agent.run_log import RunRecord, append_record, load_records


def make_record(**changes: Any) -> RunRecord:  # noqa: ANN401
    """Return the record of a run that entered its bill, apart from the given changes."""
    values: dict[str, Any] = {
        "approach": "agent only",
        "screen": "unchanged",
        "invoice_number": "INV-205",
        "model": "pretend",
        "started_at": "2026-12-29T00:00:00+00:00",
        "success": True,
        "outcome": "entered",
        "stop_reason": "finished",
        "seconds": 50,
        "model_calls": 20,
        "cost_dollars": Decimal("0.004"),
    }
    return RunRecord(**(values | changes))


def table_rows(report: str) -> list[list[str]]:
    """Return the cells of the table, without its two heading lines."""
    lines: list[str] = [line for line in report.splitlines() if line.startswith("| ")]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:]]


def test_rate_limit_waiting_is_taken_out_of_the_time_and_shown() -> None:
    """Waiting for the provider says nothing about how fast an approach is."""
    records: list[RunRecord] = [
        make_record(seconds=50),
        make_record(seconds=75, rate_limit_seconds=15, model_calls=30),
        make_record(seconds=52),
    ]
    assert table_rows(make_report(records)) == [
        ["unchanged", "agent only", "3", "3", "0", "0", "0", "0"]
        + ["52.0 (50.0 to 60.0)", "-", "15.0", "23.3", "$0.00400"]
    ]


def test_safe_stops_wrong_entries_and_unknown_runs_are_counted_apart() -> None:
    """Only a run that is known to have saved nothing wrong is a safe stop."""
    failed: dict[str, Any] = {"success": False, "outcome": "stopped"}
    records: list[RunRecord] = [
        make_record(),
        make_record(**failed, seconds=11, stop_reason="a box is missing"),
        make_record(**failed, wrong_entries=2, seconds=60, stop_reason="the saved bill is wrong"),
        make_record(**failed, wrong_entries=None, seconds=0, stop_reason="could not be checked"),
        make_record(**failed, is_result_saved=True, seconds=20, stop_reason="limit reached"),
    ]
    report: str = make_report(records)
    assert table_rows(report)[0][2:10] == ["5", "1", "1", "1", "2", "1"] + [
        "50.0 (50.0 to 50.0)",
        "20.0 (11.0 to 60.0)",
    ]
    # No failed run may disappear behind an average.
    for reason in (
        "a box is missing",
        "the saved bill is wrong",
        "could not be checked",
        "limit reached",
    ):
        assert reason in report


def test_every_screen_and_approach_gets_its_own_row_in_the_order_of_the_log() -> None:
    """The first run with a repair and the run after it must not be mixed."""
    records: list[RunRecord] = [
        make_record(approach="combined"),
        make_record(approach="combined, next run"),
        make_record(approach="combined", screen="tip closed"),
        make_record(approach="combined"),
    ]
    assert [row[:3] for row in table_rows(make_report(records))] == [
        ["unchanged", "combined", "2"],
        ["unchanged", "combined, next run", "1"],
        ["tip closed", "combined", "1"],
    ]


def test_log_is_read_back_as_it_was_written(tmp_path: Path) -> None:
    """The table is made from the log file and from nothing else."""
    records: list[RunRecord] = [make_record(), make_record(wrong_entries=None)]
    for record in records:
        append_record(tmp_path / "log.jsonl", record)
    assert load_records(tmp_path / "log.jsonl") == records
