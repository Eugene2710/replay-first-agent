"""Allow or block each action before it reaches the screen.

This is code and not a prompt, because a model can ignore or misread an instruction. Anything
that is not on a list is blocked, so something nobody thought of is refused and not allowed.
"""

from typing import Any, Protocol

from replay_agent.invoice import Invoice
from replay_agent.planner import ToolCall
from replay_agent.steps import BOX_FIELDS, COLUMN_FIELDS, Step
from replay_agent.tools import KEYS, MENU_ITEMS, TOOL_DEFINITIONS, WINDOWS, ToolError
from replay_agent.verifier import PAYABLE_ACCOUNT

MAIN_WINDOW: str = "- GnuCash"
POST_WINDOW: str = "Question"
# Buttons are allowed per window: Close shuts the tip, but in the main window it closes the bill.
ALLOWED_BUTTONS: frozenset[tuple[str, str]] = frozenset(
    {
        ("GnuCash Tip Of The Day", "Close"),
        ("New Bill", "OK"),
        ("New Bill", "Cancel"),
        (POST_WINDOW, "OK"),
        (POST_WINDOW, "Cancel"),
        (POST_WINDOW, "No, not this time"),
        (MAIN_WINDOW, "Save"),
    }
)

# These only close a window that a saved step did not expect.
POPUP_BUTTONS: frozenset[tuple[str, str]] = frozenset(
    {
        ("GnuCash Tip Of The Day", "Close"),
        (POST_WINDOW, "Cancel"),
        (POST_WINDOW, "No, not this time"),
    }
)


class ScreenFacts(Protocol):
    """What the safety check reads from the screen itself, and does not take from the model."""

    def total(self) -> str:
        """Return the total shown on the bill."""

    def payable_account(self) -> str:
        """Return the account in the posting window."""

    def posting_date(self) -> str:
        """Return the date in the posting window."""

    def open_windows(self) -> list[str]:
        """Return the titles of the open windows."""

    def is_posted(self, invoice_number: str) -> bool:
        """Tell whether the bill on the screen is posted."""

    def has_unsaved_changes(self) -> bool:
        """Tell whether GnuCash has changes that are not in the file."""


def check_action(call: ToolCall, invoice: Invoice, screen: ScreenFacts) -> None:
    """Raise ToolError unless this action is allowed on this screen for this invoice."""
    _check_arguments(call)
    arguments: dict[str, Any] = call.input
    if "window" in arguments:
        _require(arguments["window"] in WINDOWS, f"there is no window '{arguments['window']}'")

    if call.name == "click":
        button: tuple[str, str] = (arguments["window"], arguments["button"])
        _require(button in ALLOWED_BUTTONS, f"'{button[1]}' may not be clicked in '{button[0]}'")
        if button == (POST_WINDOW, "OK"):
            _check_ready_to_post(invoice, screen)
            _check_posting_window(invoice, screen)
        if button == (MAIN_WINDOW, "Save"):
            # Saving earlier would leave an unfinished bill in the book.
            _check_posted(invoice, screen)
    elif call.name == "choose_menu_item":
        _require(arguments["item"] in MENU_ITEMS, f"'{arguments['item']}' may not be chosen")
        if arguments["item"] == "Post Bill":
            _check_ready_to_post(invoice, screen)
        else:
            _check_no_bill_started(screen)
    elif call.name == "press_key":
        _require(arguments["key"] in KEYS, f"the key '{arguments['key']}' may not be pressed")
        _check_only_bill_is_open(invoice, screen)
    elif call.name == "type_text":
        _check_value(arguments["column"], arguments["text"], invoice)
        _check_only_bill_is_open(invoice, screen)
    elif call.name in ("fill_box", "choose_suggestion"):
        _check_value(arguments["label"], arguments["text"], invoice)
    elif call.name == "fill_date":
        _check_value(arguments["label"], arguments["date"], invoice)
    elif call.name == "finish":
        _check_posted(invoice, screen)
        _require(not screen.has_unsaved_changes(), "the bill is not saved yet")
    else:
        # Reading and giving up change nothing. Any other tool needs a rule here first.
        _require(call.name in ("look", "give_up"), f"there is no rule for '{call.name}'")


def check_repair_action(call: ToolCall, step: Step) -> None:
    """Raise ToolError if the model wants to do another step than the one being repaired.

    This comes on top of check_action and replaces nothing in it.
    """
    # Without this the model could finish the bill by itself: confirm a window whose box is still
    # empty, or start again and lose the boxes that earlier steps have filled.
    _check_arguments(call)
    if call.name in ("look", "press_key", "give_up"):
        return
    if call.name == "click" and (call.input["window"], call.input["button"]) in POPUP_BUTTONS:
        return
    _require(is_action_for_step(call, step), f"only this step may be done: {step.intent}")


def is_action_for_step(call: ToolCall, step: Step) -> bool:
    """Tell whether an action does what this step was saved for."""
    if call.name != step.action:
        return False
    if call.name == "press_key":
        return True
    for name in ("text", "date"):
        if call.input.get(name) != step.arguments.get(name):
            return False
    if call.name == "click" and call.input["window"] != step.arguments["window"]:
        return False
    # A saved name that this program does not know is an old name of the control. A known one
    # belongs to a certain step, so another control is then a different step.
    return _control_of(call.input) == _control_of(step.arguments) or not _is_known(step.arguments)


def _control_of(arguments: dict[str, Any]) -> str:
    """Return the name of the button, menu item, box or grid column."""
    return next(
        str(arguments[name]) for name in ("button", "item", "label", "column") if name in arguments
    )


def _is_known(arguments: dict[str, Any]) -> bool:
    """Tell whether the program has a rule for this control."""
    control: str = _control_of(arguments)
    if "button" in arguments:
        return (arguments["window"], control) in ALLOWED_BUTTONS
    return control in MENU_ITEMS or control in BOX_FIELDS or control in COLUMN_FIELDS


def _require(is_allowed: bool, reason: str) -> None:
    """Block the action unless the condition holds."""
    if not is_allowed:
        raise ToolError(f"blocked: {reason}")


def _check_arguments(call: ToolCall) -> None:
    """Block unknown tools, and arguments that are missing, extra or not text."""
    schemas: dict[str, dict[str, Any]] = {
        definition["name"]: definition["input_schema"] for definition in TOOL_DEFINITIONS
    }
    _require(call.name in schemas, f"there is no tool '{call.name}'")
    expected: set[str] = set(schemas[call.name]["required"])
    _require(set(call.input) == expected, f"{call.name} needs exactly {sorted(expected)}")
    _require(
        all(isinstance(value, str) for value in call.input.values()), "every argument must be text"
    )


def _check_value(field: str, value: str, invoice: Invoice) -> None:
    """Block a value that the invoice does not have for this box or grid column."""
    # Per field, because a quantity typed as a price is wrong although both are on the invoice.
    date: str = invoice.invoice_date.isoformat()
    allowed: dict[str, set[str]] = {
        "Bill ID": {invoice.invoice_number},
        "Billing ID": {invoice.shipment_number},
        "Vendor": {invoice.vendor},
        "Date Opened": {date},
        "Post Date": {date},
        "Enter the Entry Description": {line.description for line in invoice.lines},
        "Enter the income/expense account for the Entry, or choose one from the list": {
            line.account for line in invoice.lines
        },
        "Enter the Quantity of units for this Entry": {
            str(line.quantity) for line in invoice.lines
        },
        "Enter the unit-Price for this Entry": {str(line.unit_price) for line in invoice.lines},
    }
    _require(field in allowed, f"'{field}' may not be filled in")
    _require(value in allowed[field], f"'{value}' is not what the invoice has for '{field}'")


def _check_only_bill_is_open(invoice: Invoice, screen: ScreenFacts) -> None:
    """Block the keyboard unless this invoice's bill is open, with no other window beside it."""
    # A key goes wherever the focus is. In the account list it can open a register and write an
    # entry without a bill, and in the posting window Return would post without any check.
    windows: list[str] = screen.open_windows()
    is_bill: bool = len(windows) == 1 and f"Edit Bill - {invoice.invoice_number} - " in windows[0]
    _require(is_bill, f"keys work only while the bill is the only open window, not in {windows}")


def _check_no_bill_started(screen: ScreenFacts) -> None:
    """Block a second bill, because the first one would be saved with it."""
    is_started: bool = any(
        kind in title for title in screen.open_windows() for kind in ("Edit Bill", "View Bill")
    )
    _require(not is_started, "a bill was already started. If it cannot be completed, give up")


def _check_ready_to_post(invoice: Invoice, screen: ScreenFacts) -> None:
    """Block posting while the total on the screen is wrong. Posting is hard to undo."""
    expected: str = f"${invoice.total_charged:,.2f}"
    total: str = screen.total()
    _require(total == expected, f"the total on the screen is {total}, not {expected}")


def _check_posting_window(invoice: Invoice, screen: ScreenFacts) -> None:
    """Block posting to another account or on another date."""
    account: str = screen.payable_account()
    _require(account == PAYABLE_ACCOUNT, f"the account is '{account}', not '{PAYABLE_ACCOUNT}'")
    date: str = screen.posting_date()
    _require(date == invoice.invoice_date.isoformat(), f"the posting date is '{date}'")


def _check_posted(invoice: Invoice, screen: ScreenFacts) -> None:
    """Block an action that makes sense only after posting."""
    _require(
        screen.is_posted(invoice.invoice_number), f"{invoice.invoice_number} is not posted yet"
    )
