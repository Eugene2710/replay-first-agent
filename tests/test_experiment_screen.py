"""Do every kind of run of the experiment in the real GnuCash, with prepared actions, for free.

Run inside the container: docker compose exec desktop pytest tests/test_experiment_screen.py
"""

import subprocess
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from replay_agent import desktop
from replay_agent.enter_bill import BOOK_PATH
from replay_agent.experiment import (
    AGENT,
    COMBINED,
    LAYOUT_PATH,
    NEXT_RUN,
    OLD_LABEL,
    RENAMED,
    RENAMED_APPROVED,
    SCRIPT,
    STEPS_PATH,
    TIP_CLOSED,
    UNCHANGED,
    RealRuns,
    ScreenChange,
    set_box_label,
)
from replay_agent.gnucash_steps import placeholder_values
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import Planner, ToolCall, ToolResult, Turn, Usage
from replay_agent.run_log import RunRecord
from replay_agent.steps import Step, fill_step
from replay_agent.verifier import count_records, find_bill_problems

pytestmark = pytest.mark.desktop

INVOICE: Invoice = next(
    invoice
    for invoice in load_invoices(Path("samples/invoices.json"))
    if invoice.invoice_number == "INV-205"
)
FILL_NEW_NAME: ToolCall = ToolCall(
    "1", "fill_box", {"window": "New Bill", "label": "Reference", "text": "SHP-1003"}
)
FINISH: ToolCall = ToolCall("2", "finish", {})
GIVE_UP: ToolCall = ToolCall("3", "give_up", {"reason": "the box has an unknown name"})


class PreparedPlanner:
    """Returns one prepared action per turn, and gives up as soon as one fails."""

    model = "prepared"
    rate_limit_seconds = 0.0

    def __init__(self, *calls: ToolCall) -> None:
        """Remember the actions, which every new conversation starts from."""
        self.prepared = calls
        self.calls: list[ToolCall] = []

    def start(self, task: str) -> Planner:
        """Begin a conversation."""
        self.calls = list(self.prepared)
        return self

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Return the next action."""
        call: ToolCall = GIVE_UP
        if self.calls and not any(result.is_error for result in results):
            call = self.calls.pop(0)
        return Turn([call], Usage(), Decimal("0"), "tool_use")


@pytest.fixture(autouse=True)
def old_label() -> Iterator[None]:
    """Leave GnuCash with its own label and a fresh book, whatever a test did."""
    yield
    set_box_label(LAYOUT_PATH, OLD_LABEL)
    subprocess.run(["open-fresh-book"], check=True)


def whole_bill(change: ScreenChange) -> list[ToolCall]:
    """Return the actions of a model that enters the whole bill on this screen."""
    calls: list[ToolCall] = []
    for line in STEPS_PATH.read_text().splitlines():
        step: Step = fill_step(Step.model_validate_json(line), placeholder_values(INVOICE))
        arguments: dict[str, str] = dict(step.arguments)
        if arguments.get("label") == OLD_LABEL:
            arguments["label"] = change.box_label
        if not (change.is_tip_closed and arguments.get("button") == "Close"):
            calls.append(ToolCall("1", step.action, arguments))
    return [*calls, FINISH]


def do_run(
    change: ScreenChange, approach: str, folder: Path, *repair: ToolCall
) -> tuple[RunRecord, RealRuns]:
    """Do one run of the experiment with prepared actions."""
    runs: RealRuns = RealRuns(
        INVOICE,
        PreparedPlanner(*whole_bill(change)).start,
        PreparedPlanner(*repair).start,
        folder,
    )
    return runs.run_one(change, approach), runs


def check_entered(record: RunRecord) -> None:
    """Check the saved file here too, so that the test does not rely on the record."""
    assert record.success, record.stop_reason
    assert record.wrong_entries == 0
    assert find_bill_problems(BOOK_PATH, INVOICE) == []
    assert count_records(BOOK_PATH)["bill"] == 1


@pytest.mark.parametrize("change", [UNCHANGED, TIP_CLOSED], ids=["tip open", "tip closed"])
@pytest.mark.parametrize("approach", [SCRIPT, AGENT, COMBINED])
def test_bill_is_entered_with_and_without_the_tip(
    change: ScreenChange, approach: str, tmp_path: Path
) -> None:
    """Only the combined approach needs a repair, and only when the tip is gone."""
    record, _ = do_run(change, approach, tmp_path, FINISH)
    check_entered(record)
    if approach == COMBINED:
        assert record.model_calls == (1 if change.is_tip_closed else 0)


@pytest.mark.parametrize("approach", [SCRIPT, AGENT, COMBINED])
def test_unapproved_name_stops_every_approach(
    approach: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nobody has said what the box with the new name is for, so nothing is entered."""
    monkeypatch.setattr(desktop, "TIMEOUT_SECONDS", 3)
    record, _ = do_run(RENAMED, approach, tmp_path, FILL_NEW_NAME, FINISH)
    assert not record.success
    assert record.wrong_entries == 0
    assert count_records(BOOK_PATH)["bill"] == 0


@pytest.mark.parametrize("approach", [SCRIPT, AGENT])
def test_approved_name_helps_only_where_there_is_a_model(
    approach: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The script still looks for the old name."""
    monkeypatch.setattr(desktop, "TIMEOUT_SECONDS", 3)
    record, _ = do_run(RENAMED_APPROVED, approach, tmp_path)
    if approach == AGENT:
        check_entered(record)
        return
    assert "found 0" in record.stop_reason
    assert record.wrong_entries == 0


def test_approved_name_is_repaired_once_and_then_replayed(tmp_path: Path) -> None:
    """The first real rename in GnuCash that is repaired. The next run needs no model."""
    first, runs = do_run(RENAMED_APPROVED, COMBINED, tmp_path, FILL_NEW_NAME, FINISH)
    check_entered(first)
    assert first.model_calls == 2
    again: RunRecord = runs.run_one(RENAMED_APPROVED, NEXT_RUN)
    check_entered(again)
    assert again.model_calls == 0
