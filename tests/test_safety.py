"""Check that code, and not the model, decides which actions are allowed."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_agent import PretendScreen

from replay_agent.gnucash_safety import check_action, check_repair_action
from replay_agent.gnucash_tools import TOOL_DEFINITIONS
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import ToolCall
from replay_agent.steps import ScreenState, Step
from replay_agent.tools import ToolError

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


def check_repair(saved: tuple[str, dict[str, Any]], tried: tuple[str, dict[str, Any]]) -> None:
    """Check one action of the model while this saved step is being repaired."""
    screen: ScreenState = ScreenState(windows=[], status_bar="")
    step: Step = Step(
        intent="", action=saved[0], arguments=saved[1], expect_before=screen, expect_after=screen
    )
    check_repair_action(ToolCall("1", *tried), step)


def fill(label: str, text: str) -> tuple[str, dict[str, Any]]:
    """Return the action that fills a box in the New Bill window."""
    return "fill_box", {"window": "New Bill", "label": label, "text": text}


def press(window: str, button: str) -> tuple[str, dict[str, Any]]:
    """Return the action that clicks a button."""
    return "click", {"window": window, "button": button}


@pytest.mark.parametrize(
    ("saved", "tried"),
    [
        (SAVE, SAVE),
        (fill("Reference", "SHP-1001"), fill("Billing ID", "SHP-1001")),
        (press("New Bill", "Create"), press("New Bill", "OK")),
        (("choose_menu_item", {"item": "Approve"}), POST),
        # Reading, moving in the grid and closing a pop-up are always possible.
        (SAVE, ("look", {"window": "New Bill"})),
        (TYPE_PRICE, TAB),
        (SAVE, press("Question", "No, not this time")),
        (SAVE, press("GnuCash Tip Of The Day", "Close")),
    ],
)
def test_repair_may_do_the_failed_step(
    saved: tuple[str, dict[str, Any]], tried: tuple[str, dict[str, Any]]
) -> None:
    """Also when its control has another name now."""
    check_repair(saved, tried)


@pytest.mark.parametrize(
    ("saved", "tried"),
    [
        (fill("Reference", "SHP-1001"), press("New Bill", "OK")),
        # Starting again would lose the boxes that earlier steps have filled.
        (fill("Reference", "SHP-1001"), press("New Bill", "Cancel")),
        (fill("Reference", "SHP-1001"), NEW_BILL),
        (fill("Reference", "SHP-1001"), fill("Bill ID", "INV-203")),
        (fill("Bill ID", "SHP-1001"), fill("Billing ID", "SHP-1001")),
        (TAB, TYPE_PRICE),
        (TAB, POST),
        (NEW_BILL, POST),
        (POST, CONFIRM_POST),
        (CONFIRM_POST, SAVE),
        (press("New Bill", "OK"), press("New Bill", "Cancel")),
    ],
)
def test_repair_may_not_do_another_step(
    saved: tuple[str, dict[str, Any]], tried: tuple[str, dict[str, Any]]
) -> None:
    """The other steps are replayed, or were already done."""
    with pytest.raises(ToolError, match="blocked"):
        check_repair(saved, tried)


def test_total_that_changes_a_moment_later_is_waited_for() -> None:
    """GnuCash updates the total after the line is finished, and a replay does not pause."""
    totals: list[str] = ["$380.00", "$380.00", "$450.00"]

    class LateScreen(PretendScreen):
        def total(self) -> str:
            return totals.pop(0)

    check_action(ToolCall("1", *POST), INVOICE, LateScreen(Path("unused")))
    assert totals == []
