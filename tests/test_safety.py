"""Check that code, and not the model, decides which actions are allowed."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import ToolCall
from replay_agent.safety import check_action
from replay_agent.tools import TOOL_DEFINITIONS, ToolError

INVOICE: Invoice = load_invoices(Path(__file__).parent.parent / "samples" / "invoices.json")[0]
POST: tuple[str, dict[str, Any]] = ("choose_menu_item", {"item": "Post Bill"})
CONFIRM_POST: tuple[str, dict[str, Any]] = ("click", {"window": "Question", "button": "OK"})
BILL_WINDOW: str = "*test-books.gnucash - Edit Bill - INV-203 - GnuCash"
ACCOUNTS_WINDOW: str = "test-books.gnucash - Accounts - GnuCash"
TAB: tuple[str, dict[str, Any]] = ("press_key", {"key": "Tab"})
TYPE_PRICE: tuple[str, dict[str, Any]] = (
    "type_text",
    {"column": "Enter the unit-Price for this Entry", "text": "380.00"},
)
NEW_BILL: tuple[str, dict[str, Any]] = ("choose_menu_item", {"item": "New Bill…"})
SAVE: tuple[str, dict[str, Any]] = ("click", {"window": "- GnuCash", "button": "Save"})


def check(name: str, arguments: dict[str, Any], **changes: Any) -> None:  # noqa: ANN401
    """Check one action on a screen that is ready to post, apart from the given changes."""
    facts: dict[str, Any] = {
        "total": "$450.00",
        "payable_account": "Liabilities:Accounts Payable",
        "posting_date": "2026-12-22",
        "is_posted": True,
        "has_unsaved_changes": False,
        "open_windows": [BILL_WINDOW],
    } | changes

    def make_answer(value: object) -> Any:  # noqa: ANN401
        def answer(*_: object) -> object:
            return value

        return answer

    screen = SimpleNamespace(**{fact: make_answer(value) for fact, value in facts.items()})
    check_action(ToolCall("1", name, arguments), INVOICE, screen)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("look", {"window": "New Bill"}),
        ("click", {"window": "GnuCash Tip Of The Day", "button": "Close"}),
        ("fill_box", {"window": "New Bill", "label": "Bill ID", "text": "INV-203"}),
        ("fill_date", {"window": "New Bill", "label": "Date Opened", "date": "2026-12-22"}),
        (
            "choose_suggestion",
            {"window": "New Bill", "label": "Vendor", "text": "Example Harbour Freight"},
        ),
        TAB,
        TYPE_PRICE,
        POST,
        CONFIRM_POST,
        SAVE,
        ("finish", {}),
        ("give_up", {"reason": "unsure"}),
    ],
)
def test_needed_actions_are_allowed(name: str, arguments: dict[str, Any]) -> None:
    """Everything that entering a correct bill needs gets through."""
    check(name, arguments)


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("run_command", {"command": "ls"}),
        ("click", {"window": "- GnuCash", "button": "Close"}),
        ("click", {"window": "Question", "button": "Yes, always"}),
        ("click", {"window": "", "button": "OK"}),
        ("choose_menu_item", {"item": "Unpost Bill"}),
        ("press_key", {"key": "ctrl+q"}),
        ("fill_box", {"window": "New Bill", "label": "Bill ID", "text": "INV-204"}),
        ("fill_date", {"window": "New Bill", "label": "Date Opened", "date": "2025-12-22"}),
        ("type_text", {"column": "Enter the unit-Price for this Entry", "text": "381.00"}),
        # On the invoice, but in the wrong place.
        ("fill_box", {"window": "New Bill", "label": "Bill ID", "text": "SHP-1001"}),
        ("fill_box", {"window": "Question", "label": "Description", "text": "380.00"}),
        ("type_text", {"column": "Enter the unit-Price for this Entry", "text": "1"}),
        ("type_text", {"column": "Enter the type of Entry", "text": "SHP-1001"}),
        ("type_text", {"column": "", "text": "Fuel surcharge"}),
        # Missing, extra and wrongly typed arguments. The API does not promise to prevent them.
        ("fill_box", {"window": "New Bill", "text": "INV-203"}),
        ("press_key", {"key": "Tab", "times": "5"}),
        ("press_key", {"key": 9}),
    ],
)
def test_other_actions_are_blocked(name: str, arguments: dict[str, Any]) -> None:
    """Anything not on a list is refused, including values that are not on the invoice."""
    with pytest.raises(ToolError, match="blocked"):
        check(name, arguments)


@pytest.mark.parametrize(
    ("action", "changes", "reason"),
    [
        (POST, {"total": "$387.00"}, "total"),
        (CONFIRM_POST, {"total": "$387.00"}, "total"),
        (CONFIRM_POST, {"payable_account": "Assets:Checking"}, "account"),
        (CONFIRM_POST, {"posting_date": "2025-12-22"}, "date"),
        (SAVE, {"is_posted": False}, "not posted"),
        (("finish", {}), {"is_posted": False}, "not posted"),
        (("finish", {}), {"has_unsaved_changes": True}, "not saved"),
    ],
)
def test_actions_that_are_hard_to_undo_need_the_right_screen(
    action: tuple[str, dict[str, Any]], changes: dict[str, Any], reason: str
) -> None:
    """Posting, saving and finishing are checked against the screen at that moment."""
    with pytest.raises(ToolError, match=reason):
        check(*action, **changes)


@pytest.mark.parametrize("action", [TAB, TYPE_PRICE])
@pytest.mark.parametrize(
    "windows",
    [
        # In the account list, keys can open a register and write an entry without a bill.
        [ACCOUNTS_WINDOW],
        # In the posting window, Return would post without the checks on the OK button.
        [BILL_WINDOW, "Question"],
        # A message without a title could be answered by accident.
        [BILL_WINDOW, ""],
        ["*test-books.gnucash - Edit Bill - INV-2031 - GnuCash"],
        ["*test-books.gnucash - View Bill - INV-203 - GnuCash"],
        [],
    ],
)
def test_keyboard_works_only_in_the_bill(
    action: tuple[str, dict[str, Any]], windows: list[str]
) -> None:
    """Keys go wherever the focus is, so nothing but this invoice's bill may be open."""
    with pytest.raises(ToolError, match="blocked"):
        check(*action, open_windows=windows)


def test_only_one_bill_can_be_started() -> None:
    """Starting again would leave the first bill in the book."""
    check(*NEW_BILL, open_windows=[ACCOUNTS_WINDOW])
    with pytest.raises(ToolError, match="already"):
        check(*NEW_BILL, open_windows=[BILL_WINDOW])


def test_every_tool_is_known_to_the_safety_check() -> None:
    """A tool added later without a rule must be blocked, not allowed."""
    names: set[str] = {definition["name"] for definition in TOOL_DEFINITIONS}
    assert names == {
        "look",
        "click",
        "choose_menu_item",
        "fill_box",
        "fill_date",
        "choose_suggestion",
        "press_key",
        "type_text",
        "finish",
        "give_up",
    }
