"""Repair one step in the real GnuCash with prepared actions instead of a model.

Run inside the container: docker compose exec desktop pytest tests/test_repair_screen.py
"""

import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from replay_agent import desktop
from replay_agent.enter_bill import run_replay
from replay_agent.gnucash_screen import GnuCashScreen
from replay_agent.gnucash_steps import store_name
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import Planner, ToolCall, ToolResult, Turn, Usage
from replay_agent.repair import keep_repairs
from replay_agent.run_log import RunRecord
from replay_agent.step_store import load_steps, save_steps
from replay_agent.steps import Step
from replay_agent.verifier import count_records, find_bill_problems

pytestmark = pytest.mark.desktop

INVOICE: Invoice = next(
    invoice
    for invoice in load_invoices(Path("samples/invoices.json"))
    if invoice.invoice_number == "INV-205"
)
BOOK_PATH: Path = Path.home() / "book" / "test-books.gnucash"
STEPS: list[Step] = [
    Step.model_validate_json(line)
    for line in Path("tests/data/steps-from-inv-203.jsonl").read_text().splitlines()
]
SHIPMENT: int = next(
    number for number, step in enumerate(STEPS) if step.arguments.get("label") == "Billing ID"
)
LOOK: ToolCall = ToolCall("1", "look", {"window": "New Bill"})
FILL_SHIPMENT: ToolCall = ToolCall(
    "2", "fill_box", {"window": "New Bill", "label": "Billing ID", "text": "SHP-1003"}
)
FINISH: ToolCall = ToolCall("3", "finish", {})


class PreparedPlanner:
    """Returns one prepared action per turn, and stops the test when it is asked for more."""

    model = "prepared"
    rate_limit_seconds = 0.0

    def __init__(self, *calls: ToolCall) -> None:
        """Remember the actions."""
        self.calls = list(calls)
        self.repairs = 0
        self.results: list[ToolResult] = []

    def start(self, task: str) -> Planner:
        """Count the repairs."""
        self.repairs += 1
        return self

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Return the next action."""
        self.results += results
        return Turn([self.calls.pop(0)], Usage(), Decimal("0"), "tool_use")


@pytest.fixture(autouse=True)
def fresh_book() -> None:
    """Start with GnuCash open on a fresh book."""
    subprocess.run(["open-fresh-book"], check=True)


def replay(planner: PreparedPlanner, store_path: Path) -> RunRecord:
    """Replay the saved steps, with the prepared actions for a repair."""
    return run_replay(INVOICE, BOOK_PATH, store_path, GnuCashScreen(), start_planner=planner.start)


def check_saved_bill(record: RunRecord) -> None:
    """Check the saved file here too, so that the test does not rely on the record."""
    assert record.success, record.stop_reason
    assert record.wrong_entries == 0
    assert find_bill_problems(BOOK_PATH, INVOICE) == []
    assert count_records(BOOK_PATH)["bill"] == 1


# An old name is refused by the safety check. A wrong window is allowed by it, so there the
# control is really looked for on the screen and not found.
@pytest.mark.parametrize("change", [{"label": "Reference"}, {"window": "Question"}])
def test_changed_control_is_repaired_once(
    change: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The finish check of this step without a paid model. The next run needs no repair."""
    monkeypatch.setattr(desktop, "TIMEOUT_SECONDS", 3)
    store_path: Path = tmp_path / "steps.db"
    old: Step = STEPS[SHIPMENT].model_copy(update={"arguments": STEPS[SHIPMENT].arguments | change})
    save_steps(store_path, store_name(INVOICE), [*STEPS[:SHIPMENT], old, *STEPS[SHIPMENT + 1 :]])

    planner: PreparedPlanner = PreparedPlanner(LOOK, FILL_SHIPMENT, FINISH)
    record: RunRecord = replay(planner, store_path)
    check_saved_bill(record)
    assert planner.repairs == 1
    assert record.model_calls == 3
    keep_repairs(store_name(INVOICE), record, store_path)
    assert load_steps(store_path, store_name(INVOICE)) == STEPS

    subprocess.run(["open-fresh-book"], check=True)
    again: RunRecord = replay(PreparedPlanner(), store_path)
    check_saved_bill(again)
    assert again.model_calls == 0


def test_closed_tip_is_repaired_and_the_step_is_kept(tmp_path: Path) -> None:
    """A real change of the screen: a person already closed the tip of the day."""
    store_path: Path = tmp_path / "steps.db"
    save_steps(store_path, store_name(INVOICE), STEPS)
    desktop.click("Tip Of The Day", "push button", "Close")
    planner: PreparedPlanner = PreparedPlanner(FINISH)
    record: RunRecord = replay(planner, store_path)
    check_saved_bill(record)
    assert planner.repairs == 1
    keep_repairs(store_name(INVOICE), record, store_path)
    assert load_steps(store_path, store_name(INVOICE)) == STEPS


@pytest.mark.parametrize("keys", [["Return", "Tab", "Tab"], ["Tab"] * 7])
def test_repair_that_leaves_the_line_saves_nothing(keys: list[str], tmp_path: Path) -> None:
    """Before this was refused, both ways ended in a wrong bill with the right total."""
    store_path: Path = tmp_path / "steps.db"
    position: int = 1 + next(
        number for number, step in enumerate(STEPS) if step.action == "type_text"
    )
    old: Step = STEPS[position].model_copy(update={"arguments": {"key": "Down"}})
    save_steps(store_path, store_name(INVOICE), [*STEPS[:position], old, *STEPS[position + 1 :]])
    presses: list[ToolCall] = [ToolCall("4", "press_key", {"key": key}) for key in keys]
    give_up: ToolCall = ToolCall("5", "give_up", {"reason": "the line was left"})
    planner: PreparedPlanner = PreparedPlanner(*presses, FINISH, give_up)
    record: RunRecord = replay(planner, store_path)
    assert not record.success
    assert "left the line" in planner.results[-1].text
    assert record.wrong_entries == 0
    assert count_records(BOOK_PATH)["bill"] == 0
