"""Check the order, the budget and the log of the experiment without GnuCash and without a model."""

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from replay_agent.enter_bill import start_record
from replay_agent.experiment import (
    AGENT,
    COMBINED,
    NEXT_RUN,
    RENAMED_APPROVED,
    RENAMED_TOLD,
    RUN_COST_LIMIT,
    SCREENS,
    SCRIPT,
    ScreenChange,
    make_order,
    run_all,
    set_box_label,
    tell_about_names,
)
from replay_agent.planner import Planner
from replay_agent.run_log import RunRecord, load_records


def pretend_run(change: ScreenChange, approach: str) -> RunRecord:
    """Return a record that cost one cent, except for the script."""
    record: RunRecord = start_record(approach, "INV-205")
    record.success = True
    record.cost_dollars = Decimal("0") if approach == SCRIPT else Decimal("0.01")
    return record


def test_every_kind_of_run_is_done_equally_often() -> None:
    """Five of each: three approaches on five screens, and the run after a repair."""
    order: list[tuple[ScreenChange, str]] = make_order(5)
    assert len(order) == 85
    for change in SCREENS:
        for approach in (SCRIPT, AGENT, COMBINED):
            assert order.count((change, approach)) == 5
    for change in (RENAMED_APPROVED, RENAMED_TOLD):
        assert order.count((change, NEXT_RUN)) == 5


def test_next_run_comes_directly_after_the_repair_it_uses() -> None:
    """It replays the steps that the run before it repaired."""
    order: list[tuple[ScreenChange, str]] = make_order(5)
    for position, (change, approach) in enumerate(order):
        if approach == NEXT_RUN:
            assert order[position - 1] == (change, COMBINED)


def test_no_approach_always_goes_first() -> None:
    """The computer can get slower or faster over time, which must not favour one approach."""
    first: set[str] = {make_order(3)[start][1] for start in (0, 17, 34)}
    assert first == {SCRIPT, AGENT, COMBINED}


def test_model_is_told_about_the_new_name_only_on_one_screen() -> None:
    """The two screens are the same, so any difference comes from this sentence."""
    told: list[str] = []

    def start(task: str) -> Planner:
        told.append(task)
        return SimpleNamespace()

    for change in SCREENS:
        tell_about_names(start, change)("the task")
    assert [task == "the task" for task in told] == [True, True, True, True, False]
    assert SCREENS[-1] == RENAMED_TOLD
    assert "'Reference'" in told[-1] and "'Billing ID'" in told[-1]


def test_all_runs_are_logged_with_their_screen(tmp_path: Path) -> None:
    """The table can be made from the log alone."""
    log_path: Path = tmp_path / "log.jsonl"
    order: list[tuple[ScreenChange, str]] = make_order(1)
    assert run_all(order, pretend_run, log_path, Decimal("1")) == "all 17 runs done"
    logged: list[tuple[str, str]] = [
        (record.screen, record.approach) for record in load_records(log_path)
    ]
    assert logged == [(change.name, approach) for change, approach in order]


def test_paid_run_that_could_pass_the_budget_is_not_started(tmp_path: Path) -> None:
    """Checked before a run with its highest possible cost, because afterwards is too late."""
    log_path: Path = tmp_path / "log.jsonl"
    # Twice, because the limit is checked before a call, so the last call can go over it.
    budget: Decimal = 2 * RUN_COST_LIMIT + Decimal("0.015")
    message: str = run_all(make_order(5), pretend_run, log_path, budget)
    assert "budget" in message
    records: list[RunRecord] = load_records(log_path)
    assert sum(record.cost_dollars for record in records) == Decimal("0.02")


def test_next_run_is_left_out_when_nothing_was_repaired(tmp_path: Path) -> None:
    """It would do a first repair of its own, and count it as if the repair had not been kept."""

    def failing_run(change: ScreenChange, approach: str) -> RunRecord:
        return start_record(approach, "INV-205")

    log_path: Path = tmp_path / "log.jsonl"
    run_all(make_order(1), failing_run, log_path, Decimal("1"))
    approaches: list[str] = [record.approach for record in load_records(log_path)]
    assert NEXT_RUN not in approaches
    assert len(approaches) == 15


def test_run_that_could_not_be_prepared_is_logged_as_unknown(tmp_path: Path) -> None:
    """It says nothing about the approach, so it may not count as a safe stop."""

    def broken_run(change: ScreenChange, approach: str) -> RunRecord:
        raise RuntimeError("GnuCash did not open")

    log_path: Path = tmp_path / "log.jsonl"
    run_all(make_order(1)[:2], broken_run, log_path, Decimal("1"))
    records: list[RunRecord] = load_records(log_path)
    assert [record.wrong_entries for record in records] == [None, None]
    assert "GnuCash did not open" in records[0].stop_reason


def test_old_log_is_never_added_to(tmp_path: Path) -> None:
    """Two experiments in one file would be mixed in one table."""
    log_path: Path = tmp_path / "log.jsonl"
    log_path.write_text("")
    with pytest.raises(FileExistsError):
        run_all(make_order(1), pretend_run, log_path, Decimal("1"))


def test_box_is_renamed_and_renamed_back(tmp_path: Path) -> None:
    """The label is in the layout file twice: for a new bill and for an opened one."""
    layout_path: Path = tmp_path / "layout.glade"
    original: str = "<a>Billing ID</a><b>Date Opened</b><c>Billing ID</c>"
    layout_path.write_text(original)
    set_box_label(layout_path, "Reference")
    assert layout_path.read_text() == original.replace("Billing ID", "Reference")
    set_box_label(layout_path, "Billing ID")
    assert layout_path.read_text() == original


def test_layout_without_the_label_is_refused(tmp_path: Path) -> None:
    """Otherwise a run on an unchanged screen would be logged as a changed one."""
    layout_path: Path = tmp_path / "layout.glade"
    layout_path.write_text("<a>Something else</a>")
    with pytest.raises(ValueError, match="found 0"):
        set_box_label(layout_path, "Reference")
