"""Run the whole agent loop in the real GnuCash with prepared actions instead of a model.

This proves that the tools and the safety check work together, without paying for a model.
Run inside the container: docker compose exec desktop pytest tests/test_gnucash_screen.py
"""

import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from replay_agent.agent import Limits, run_agent
from replay_agent.gnucash_screen import GnuCashScreen
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import ToolCall, ToolResult, Turn, Usage
from replay_agent.run_log import RunRecord
from replay_agent.safety import check_action
from replay_agent.tools import ToolError

pytestmark = pytest.mark.desktop

INVOICE: Invoice = load_invoices(Path("samples/invoices.json"))[0]
BOOK_PATH: Path = Path.home() / "book" / "test-books.gnucash"


class PreparedPlanner:
    """Returns one prepared action per turn and stops the test when one fails."""

    model = "prepared"
    rate_limit_seconds = 0.0

    def __init__(self, actions: list[tuple[str, dict[str, str]]]) -> None:
        """Remember the actions."""
        self.actions = actions
        self.answers: list[str] = []

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Return the next action, or a type_text for the column the status bar showed."""
        self.answers += [result.text for result in results]
        assert not any(result.is_error for result in results), results
        name, arguments = self.actions.pop(0)
        return Turn([ToolCall("1", name, arguments)], Usage(), Decimal("0"), "tool_use")


@pytest.fixture(autouse=True)
def fresh_book() -> None:
    """Start with GnuCash open on a fresh book."""
    subprocess.run(["open-fresh-book"], check=True)


def test_prepared_actions_enter_a_verified_bill() -> None:
    """Every tool a model needs for a whole bill works on the real screen."""
    new_bill: str = "New Bill"
    actions: list[tuple[str, dict[str, str]]] = [
        ("click", {"window": "GnuCash Tip Of The Day", "button": "Close"}),
        ("choose_menu_item", {"item": "New Bill…"}),
        ("look", {"window": new_bill}),
        ("fill_box", {"window": new_bill, "label": "Bill ID", "text": "INV-203"}),
        ("fill_date", {"window": new_bill, "label": "Date Opened", "date": "2026-12-22"}),
        ("choose_suggestion", {"window": new_bill, "label": "Vendor", "text": INVOICE.vendor}),
        ("fill_box", {"window": new_bill, "label": "Billing ID", "text": "SHP-1001"}),
        ("click", {"window": new_bill, "button": "OK"}),
    ]
    # Go one column too far and back, because a model can overshoot.
    actions += [("press_key", {"key": key}) for key in ("Tab", "Tab", "shift+Tab", "shift+Tab")]
    for line in INVOICE.lines:
        for column, text in (
            ("Enter the Entry Description", line.description),
            ("Enter the type of Entry", ""),
            (
                "Enter the income/expense account for the Entry, or choose one from the list",
                line.account,
            ),
            ("Enter the Quantity of units for this Entry", str(line.quantity)),
            ("Enter the unit-Price for this Entry", str(line.unit_price)),
        ):
            actions.append(("press_key", {"key": "Tab"}))
            if text:
                actions.append(("type_text", {"column": column, "text": text}))
        actions.append(("press_key", {"key": "Return"}))
    actions += [
        ("choose_menu_item", {"item": "Post Bill"}),
        ("look", {"window": "Question"}),
        ("click", {"window": "Question", "button": "OK"}),
        ("click", {"window": "- GnuCash", "button": "Save"}),
        ("finish", {}),
    ]
    planner: PreparedPlanner = PreparedPlanner(actions)
    limits: Limits = Limits(model_calls=len(actions), cost_dollars=Decimal("1"))
    record: RunRecord = run_agent(INVOICE, BOOK_PATH, planner, GnuCashScreen(), limits)
    assert record.stop_reason == "finished"
    assert record.success
    assert record.wrong_entries == 0
    # What a model would see, so that it can match boxes with their labels.
    assert "box beside 'Billing ID' contains ''" in planner.answers[2]
    assert "status bar: Enter the Entry Description" in planner.answers


def test_keyboard_cannot_leave_the_bill() -> None:
    """The two ways found in review to write or post something without a check."""
    screen: GnuCashScreen = GnuCashScreen()

    def act(name: str, **arguments: str) -> None:
        call: ToolCall = ToolCall("1", name, arguments)
        check_action(call, INVOICE, screen)
        screen.run(call)

    act("click", window="GnuCash Tip Of The Day", button="Close")
    # On the account list, Return opens a register where an entry can be typed.
    with pytest.raises(ToolError, match="blocked"):
        act("press_key", key="Return")

    act("choose_menu_item", item="New Bill…")
    with pytest.raises(ToolError, match="blocked"):
        act("press_key", key="Return")
    act("fill_box", window="New Bill", label="Bill ID", text="INV-203")
    act("choose_suggestion", window="New Bill", label="Vendor", text=INVOICE.vendor)
    act("click", window="New Bill", button="OK")
    act("press_key", key="Tab")
    with pytest.raises(ToolError, match="already"):
        act("choose_menu_item", item="New Bill…")

    # Opened directly, because the safety check would refuse it while the total is zero.
    screen.run(ToolCall("1", "choose_menu_item", {"item": "Post Bill"}))
    with pytest.raises(ToolError, match="blocked"):
        act("press_key", key="Return")
