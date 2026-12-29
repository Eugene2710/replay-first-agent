"""Turn a verified run into steps that also fit other invoices.

Every value from the invoice becomes a placeholder, such as {invoice_number}. A value that cannot
be matched to a field raises StepError, because it would be typed into the next invoice's bill.
"""

import re
from typing import Any

from pydantic import BaseModel, ConfigDict

from replay_agent.invoice import Invoice
from replay_agent.run_log import RunRecord

# Which field of the invoice belongs in each box and in each column of the grid.
BOX_FIELDS: dict[str, str] = {
    "Bill ID": "invoice_number",
    "Billing ID": "shipment_number",
    "Vendor": "vendor",
    "Date Opened": "invoice_date",
    "Post Date": "invoice_date",
}
PRICE_COLUMN: str = "Enter the unit-Price for this Entry"
COLUMN_FIELDS: dict[str, str] = {
    "Enter the Entry Description": "description",
    "Enter the income/expense account for the Entry, or choose one from the list": "account",
    "Enter the Quantity of units for this Entry": "quantity",
    PRICE_COLUMN: "unit_price",
}
# The Action column stays empty, and outside the grid the status bar is empty.
FIXED_STATUS_TEXTS: frozenset[str] = frozenset({"", "Enter the type of Entry", *COLUMN_FIELDS})
# GnuCash sets the posting date to the bill's own date, so it does not have to be filled in.
OPTIONAL_BOXES: frozenset[str] = frozenset({"Post Date"})
# What a click or menu item is for. A repair needs this when the control has another name.
CONTROL_INTENTS: dict[tuple[str, str], str] = {
    ("GnuCash Tip Of The Day", "Close"): "Close the tip of the day",
    ("New Bill", "OK"): "Confirm the New Bill window, which opens the bill",
    ("Question", "OK"): "Confirm the posting",
    ("- GnuCash", "Save"): "Save the book",
    ("", "New Bill…"): "Open the window for a new bill",
    ("", "Post Bill"): "Open the window for posting the bill",
}
# These actions change nothing on the screen.
ACTIONS_LEFT_OUT: frozenset[str] = frozenset({"look", "finish"})


class StepError(Exception):
    """A run cannot be saved as steps, or a step does not fit an invoice."""


class ScreenState(BaseModel):
    """What the screen shows at one moment, apart from the contents of the windows."""

    model_config = ConfigDict(frozen=True)

    windows: list[str]
    status_bar: str


class Step(BaseModel):
    """One action that can be repeated, and what the screen should show before and after it."""

    model_config = ConfigDict(frozen=True)

    intent: str
    action: str
    arguments: dict[str, str]
    expect_before: ScreenState
    expect_after: ScreenState


def placeholder_values(invoice: Invoice) -> dict[str, str]:
    """Return the text that belongs in each placeholder for this invoice."""
    values: dict[str, str] = {
        "{invoice_number}": invoice.invoice_number,
        "{shipment_number}": invoice.shipment_number,
        "{vendor}": invoice.vendor,
        "{invoice_date}": invoice.invoice_date.isoformat(),
        # As in the status bar. Seen in GnuCash: 'Saturday 05 December 2026', with the zero.
        "{invoice_date_in_words}": invoice.invoice_date.strftime("%A %d %B %Y"),
    }
    for number, line in enumerate(invoice.lines):
        for field in COLUMN_FIELDS.values():
            values[f"{{lines[{number}].{field}}}"] = str(getattr(line, field))
    return values


def fill_placeholders(text: str, invoice: Invoice) -> str:
    """Put this invoice's values in the place of the placeholders."""
    values: dict[str, str] = placeholder_values(invoice)

    def value_of(match: re.Match[str]) -> str:
        if match[0] not in values:
            raise StepError(f"{invoice.invoice_number} has no value for {match[0]}")
        return values[match[0]]

    return re.sub(r"\{[^{}]*\}", value_of, text)


def describe_intent(action: str, arguments: dict[str, str], after: ScreenState) -> str:
    """Say what a step is for, with placeholders and without the name of a box."""
    value: str = arguments.get("text", arguments.get("date", ""))
    if value:
        # '{lines[0].unit_price}' becomes 'unit price'. A box name would mislead once it changes.
        field: str = value.strip("{}").split(".")[-1].replace("_", " ")
        return f"Enter the {field}: {value}"
    if action == "press_key":
        return f"Move in the grid until the status bar shows '{after.status_bar}'"
    window: str = arguments.get("window", "")
    control: str = arguments.get("button", arguments.get("item", ""))
    return CONTROL_INTENTS.get((window, control), f"Use '{control}'")


def fill_step(step: Step, invoice: Invoice) -> Step:
    """Return the step as it should be done for this invoice."""

    def fill_state(state: ScreenState) -> ScreenState:
        return ScreenState(
            windows=[fill_placeholders(title, invoice) for title in state.windows],
            status_bar=fill_placeholders(state.status_bar, invoice),
        )

    return Step(
        intent=fill_placeholders(step.intent, invoice),
        action=step.action,
        arguments={
            name: fill_placeholders(value, invoice) for name, value in step.arguments.items()
        },
        expect_before=fill_state(step.expect_before),
        expect_after=fill_state(step.expect_after),
    )


def make_steps(invoice: Invoice, record: RunRecord) -> list[Step]:
    """Return the steps of a verified run, or raise StepError if they cannot be reused safely."""
    # success is set only after the verifier has compared the saved file with the invoice.
    if not record.success:
        raise StepError("the run was not verified")
    maker: _StepMaker = _StepMaker(invoice)
    steps: list[Step] = [
        maker.make_step(action)
        for action in record.actions
        if not action["is_error"] and action["tool"] not in ACTIONS_LEFT_OUT
    ]
    maker.check_every_field_was_filled()
    return steps


class _StepMaker:
    """Goes through a run in order, and keeps track of which invoice line is being typed."""

    def __init__(self, invoice: Invoice) -> None:
        """Start before the first line."""
        self._invoice = invoice
        self._values = placeholder_values(invoice)
        self._finished_lines = 0
        self._is_price_typed = False
        self._last_typed: tuple[str, str] | None = None
        self._filled: set[tuple[str, str]] = set()

    def make_step(self, action: dict[str, Any]) -> Step:
        """Turn one recorded action into a step."""
        if action["before"] is None or action["after"] is None:
            raise StepError("the screen could not be read during the run")
        # In this order: the screen before the action still shows the previously typed value.
        before: ScreenState = self._match_state(action["before"])
        arguments: dict[str, str] = self._match_arguments(action["input"])
        after: ScreenState = self._match_state(action["after"])
        if arguments.get("column") == PRICE_COLUMN:
            self._is_price_typed = True
        # Two lines can hold the same value, so the value does not tell which line it belongs to.
        # A line is finished when a key leads from its price back to the date column. Only after
        # a price, because the date can also be reached by going backwards.
        is_at_date: bool = after.status_bar == "{invoice_date_in_words}"
        if action["tool"] == "press_key" and is_at_date and self._is_price_typed:
            self._finished_lines += 1
            self._is_price_typed = False
        return Step(
            intent=describe_intent(action["tool"], arguments, after),
            action=action["tool"],
            arguments=arguments,
            expect_before=before,
            expect_after=after,
        )

    def check_every_field_was_filled(self) -> None:
        """Raise if GnuCash's own default was used, which may be wrong for the next invoice."""
        # This also catches a wrongly counted line, because another line is then left empty.
        needed: set[tuple[str, str]] = {
            (label, f"{{{field}}}")
            for label, field in BOX_FIELDS.items()
            if label not in OPTIONAL_BOXES
        }
        for number in range(len(self._invoice.lines)):
            for column, field in COLUMN_FIELDS.items():
                needed.add((column, f"{{lines[{number}].{field}}}"))
        missing: set[tuple[str, str]] = needed - self._filled
        if missing:
            names: list[str] = sorted(placeholder for _, placeholder in missing)
            raise StepError(f"never filled in during the run: {', '.join(names)}")

    def _match_arguments(self, arguments: dict[str, str]) -> dict[str, str]:
        """Replace the typed value, if there is one. The rest names a control and stays."""
        matched: dict[str, str] = dict(arguments)
        for name in ("text", "date"):
            if name in arguments:
                place: str = arguments["column"] if "column" in arguments else arguments["label"]
                placeholder: str = self._placeholder_for(place)
                # Compared, and not just replaced, so that a wrong guess about the line is found.
                if self._values.get(placeholder) != arguments[name]:
                    raise StepError(f"'{arguments[name]}' in '{place}' is not {placeholder}")
                matched[name] = placeholder
                self._filled.add((place, placeholder))
                self._last_typed = (arguments[name], placeholder)
        return matched

    def _placeholder_for(self, place: str) -> str:
        """Return the placeholder that belongs in a box or grid column at this moment."""
        if place in COLUMN_FIELDS:
            return f"{{lines[{self._finished_lines}].{COLUMN_FIELDS[place]}}}"
        if place in BOX_FIELDS:
            return f"{{{BOX_FIELDS[place]}}}"
        raise StepError(f"no invoice field belongs in '{place}'")

    def _match_state(self, state: dict[str, Any]) -> ScreenState:
        """Replace the invoice's values in what the screen showed."""
        return ScreenState(
            windows=[self._match_title(title) for title in state["windows"]],
            status_bar=self._match_status_bar(state["status_bar"]),
        )

    def _match_title(self, title: str) -> str:
        """Replace the invoice number in a window title."""
        matched: str = _whole_words(self._invoice.invoice_number).sub("{invoice_number}", title)
        for value in self._values.values():
            if _whole_words(value).search(matched):
                raise StepError(f"'{value}' is not expected in the window title '{title}'")
        return matched

    def _match_status_bar(self, text: str) -> str:
        """Replace the date, or the value that was just typed, which GnuCash repeats there."""
        if text in FIXED_STATUS_TEXTS:
            return text
        if text == self._values["{invoice_date_in_words}"]:
            return "{invoice_date_in_words}"
        if self._last_typed is not None and text == self._last_typed[0]:
            return self._last_typed[1]
        # For example '1.00', which GnuCash shows when it fills in a line by itself.
        raise StepError(f"the status bar showed '{text}', which this program does not know")


def _whole_words(value: str) -> re.Pattern[str]:
    """Return a pattern that finds a value, but not as a part of a longer word or number."""
    return re.compile(rf"(?<!\w){re.escape(value)}(?!\w)")
