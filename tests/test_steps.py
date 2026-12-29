"""Check that a verified run becomes steps that hold no values of its own invoice."""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from replay_agent.gnucash_steps import make_steps, placeholder_values
from replay_agent.invoice import Invoice, InvoiceLine, load_invoices
from replay_agent.run_log import RunRecord
from replay_agent.steps import Step, StepError, fill_placeholders, fill_step

INVOICE: Invoice = load_invoices(Path(__file__).parent.parent / "samples" / "invoices.json")[0]
OTHER_INVOICE: Invoice = Invoice.model_validate(
    {
        "invoice_number": "INV-300",
        "vendor": "Another Carrier",
        "shipment_number": "SHP-2000",
        "invoice_date": "2027-01-05",
        "currency": "USD",
        "lines": [
            {"description": "Road", "account": "Expenses:Road", "quantity": "2", "unit_price": "9"},
            {"description": "Toll", "account": "Expenses:Toll", "quantity": "3", "unit_price": "4"},
        ],
        "total_charged": "30.00",
        "agreed_price": "30.00",
    }
)
DESCRIPTION: str = "Enter the Entry Description"
ACCOUNT: str = "Enter the income/expense account for the Entry, or choose one from the list"
QUANTITY: str = "Enter the Quantity of units for this Entry"
UNIT_PRICE: str = "Enter the unit-Price for this Entry"
MAIN: str = "- GnuCash"


class PretendRun:
    """Writes down actions as the agent loop does, with the screens seen in the real GnuCash."""

    def __init__(self, invoice: Invoice) -> None:
        """Start with the list of accounts on the screen."""
        self.invoice = invoice
        self.actions: list[dict[str, Any]] = []
        self.state: dict[str, Any] = {"windows": ["book - Accounts - GnuCash"], "status_bar": ""}

    def act(
        self,
        tool: str,
        arguments: dict[str, str],
        windows: list[str] | None = None,
        status_bar: str | None = None,
        is_error: bool = False,
    ) -> None:
        """Add one action, and the screen it led to where that is different."""
        before: dict[str, Any] = self.state
        self.state = {
            "windows": before["windows"] if windows is None else windows,
            "status_bar": before["status_bar"] if status_bar is None else status_bar,
        }
        self.actions.append(
            {"tool": tool, "input": arguments, "answer": "", "is_error": is_error}
            | {"before": before, "after": self.state}
        )

    def enter_line(self, line: InvoiceLine, last_key: str = "Return") -> None:
        """Type one line into the grid. The status bar repeats every typed value."""
        for column, text in (
            (DESCRIPTION, line.description),
            ("Enter the type of Entry", ""),
            (ACCOUNT, line.account),
            (QUANTITY, str(line.quantity)),
            (UNIT_PRICE, str(line.unit_price)),
        ):
            self.act("press_key", {"key": "Tab"}, status_bar=column)
            if text:
                self.act("type_text", {"column": column, "text": text}, status_bar=text)
        date_in_words: str = self.invoice.invoice_date.strftime("%A %d %B %Y")
        self.act("press_key", {"key": last_key}, status_bar=date_in_words)

    def open_bill(self) -> None:
        """Fill in the New Bill window and confirm it."""
        invoice: Invoice = self.invoice
        accounts: str = "*book - Accounts - GnuCash"
        filled: list[str] = [accounts, f"New Bill - {invoice.invoice_number}"]
        date: str = invoice.invoice_date.isoformat()
        self.act("choose_menu_item", {"item": "New Bill…"}, [accounts, "New Bill"])
        for tool, label, name, value in (
            ("fill_box", "Bill ID", "text", invoice.invoice_number),
            ("fill_date", "Date Opened", "date", date),
            ("choose_suggestion", "Vendor", "text", invoice.vendor),
            ("fill_box", "Billing ID", "text", invoice.shipment_number),
        ):
            self.act(tool, {"window": "New Bill", "label": label, name: value}, filled)
        opened: list[str] = [f"*book - Edit Bill - {invoice.invoice_number} - GnuCash"]
        self.act("click", {"window": "New Bill", "button": "OK"}, opened)

    def post_and_save(self) -> None:
        """Post the bill, save the book and finish."""
        title: str = f"book - View Bill - {self.invoice.invoice_number} - GnuCash"
        question: list[str] = [*self.state["windows"], "Question"]
        self.act("choose_menu_item", {"item": "Post Bill"}, question)
        self.act("click", {"window": "Question", "button": "OK"}, ["*" + title])
        self.act("click", {"window": MAIN, "button": "Save"}, [title])
        self.act("finish", {})

    def record(self, success: bool = True) -> RunRecord:
        """Return the record of the run."""
        return RunRecord(
            approach="agent only",
            invoice_number=self.invoice.invoice_number,
            model="pretend",
            started_at="2026-12-29T00:00:00+00:00",
            success=success,
            actions=self.actions,
        )


def whole_run(invoice: Invoice) -> PretendRun:
    """Return a run that entered every part of a bill."""
    run: PretendRun = PretendRun(invoice)
    run.open_bill()
    for line in invoice.lines:
        run.enter_line(line)
    run.post_and_save()
    return run


def original_steps(run: PretendRun) -> list[Step]:
    """Return what the run did, without any placeholders and without saying what it is for."""
    return [
        Step(
            intent="",
            action=action["tool"],
            arguments=action["input"],
            expect_before=action["before"],
            expect_after=action["after"],
        )
        for action in run.actions
        if action["tool"] != "finish"
    ]


def without_intents(steps: list[Step]) -> list[Step]:
    """Return the steps without their descriptions, which a run does not record."""
    return [step.model_copy(update={"intent": ""}) for step in steps]


def find_values(steps: list[Step], invoice: Invoice) -> list[str]:
    """Return the invoice's values that are written in the steps."""
    text: str = json.dumps([step.model_dump() for step in steps], ensure_ascii=False)
    # Without the placeholders, because the 1 in {lines[1].quantity} is not a quantity.
    text = re.sub(r"\{(invoice|vendor|shipment|lines)[^{}]*\}", "", text)
    values: list[str] = [
        invoice.invoice_number,
        invoice.vendor,
        invoice.shipment_number,
        invoice.invoice_date.isoformat(),
        invoice.invoice_date.strftime("%A %d %B %Y"),
        str(invoice.total_charged),
    ]
    for line in invoice.lines:
        values += [line.description, line.account, str(line.quantity), str(line.unit_price)]
    return [value for value in values if re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text)]


def test_steps_hold_no_values_of_the_invoice() -> None:
    """Neither the actions nor the expected screens mention INV-203."""
    run: PretendRun = whole_run(INVOICE)
    # The search itself must work, or finding nothing would prove nothing.
    assert len(find_values(original_steps(run), INVOICE)) == 13
    assert find_values(make_steps(INVOICE, run.record()), INVOICE) == []


def test_filling_in_the_same_invoice_gives_the_original_actions() -> None:
    """Nothing is lost by using placeholders."""
    run: PretendRun = whole_run(INVOICE)
    steps: list[Step] = make_steps(INVOICE, run.record())
    filled: list[Step] = [fill_step(step, placeholder_values(INVOICE)) for step in steps]
    assert without_intents(filled) == original_steps(run)


def test_filling_in_another_invoice_gives_the_actions_for_that_invoice() -> None:
    """Every value lands in its own field, also where INV-203 has the same value twice."""
    steps: list[Step] = make_steps(INVOICE, whole_run(INVOICE).record())
    expected: list[Step] = original_steps(whole_run(OTHER_INVOICE))
    filled: list[Step] = [fill_step(step, placeholder_values(OTHER_INVOICE)) for step in steps]
    assert without_intents(filled) == expected


def test_every_step_says_what_it_is_for() -> None:
    """A repair needs the purpose, because the name of the control may be what changed."""
    steps: list[Step] = make_steps(INVOICE, whole_run(INVOICE).record())
    intents: list[str] = [
        fill_step(step, placeholder_values(OTHER_INVOICE)).intent for step in steps
    ]
    assert intents[:6] == [
        "Open the window for a new bill",
        "Enter the invoice number: INV-300",
        "Enter the invoice date: 2027-01-05",
        "Enter the vendor: Another Carrier",
        "Enter the shipment number: SHP-2000",
        "Confirm the New Bill window, which opens the bill",
    ]
    assert "Enter the unit price: 9" in intents
    assert f"Move in the grid until the status bar shows '{QUANTITY}'" in intents
    assert intents[-3:] == [
        "Open the window for posting the bill",
        "Confirm the posting",
        "Save the book",
    ]


def test_a_line_can_also_be_finished_with_tab() -> None:
    """GnuCash goes to the next line after the price with either key."""
    run: PretendRun = PretendRun(INVOICE)
    run.open_bill()
    for line in INVOICE.lines:
        run.enter_line(line, last_key="Tab")
    run.post_and_save()
    steps: list[Step] = make_steps(INVOICE, run.record())
    typed: list[str] = [step.arguments["text"] for step in steps if step.action == "type_text"]
    fields: tuple[str, ...] = ("description", "account", "quantity", "unit_price")
    assert typed == [f"{{lines[{number}].{field}}}" for number in (0, 1) for field in fields]


def test_looks_failed_actions_and_finish_are_left_out() -> None:
    """They changed nothing, so replaying them would only cost time."""
    run: PretendRun = PretendRun(INVOICE)
    run.act("look", {"window": MAIN})
    run.act("click", {"window": "New Bill", "button": "OK"}, is_error=True)
    run.open_bill()
    for line in INVOICE.lines:
        run.enter_line(line)
    run.post_and_save()
    expected: list[Step] = make_steps(INVOICE, whole_run(INVOICE).record())
    assert make_steps(INVOICE, run.record()) == expected


def test_unverified_run_gives_no_steps() -> None:
    """Only the verifier can say that the actions were right."""
    with pytest.raises(StepError, match="verified"):
        make_steps(INVOICE, whole_run(INVOICE).record(success=False))


def change_typed_value(run: PretendRun) -> None:
    """Put the second line's price in the first line."""
    typed: list[dict[str, Any]] = [
        action for action in run.actions if action["input"].get("column") == UNIT_PRICE
    ]
    typed[0]["input"] = typed[1]["input"]


def change_label(run: PretendRun) -> None:
    """Fill a box that belongs to no field of an invoice."""
    run.actions[1]["input"] = run.actions[1]["input"] | {"label": "Notes"}


def show_unknown_status(run: PretendRun) -> None:
    """Show a value that GnuCash filled in by itself, as it does for a repeated description."""
    run.state = run.state | {"status_bar": "1.00"}
    run.act("press_key", {"key": "Tab"}, status_bar="")


def show_value_in_title(run: PretendRun) -> None:
    """Show the shipment number in a title, where no placeholder is expected."""
    run.act("press_key", {"key": "Tab"}, ["book - SHP-1001 - GnuCash"])


def lose_screen(run: PretendRun) -> None:
    """Leave out what the screen showed, as when it could not be read."""
    run.actions[3]["after"] = None


def add_line(run: PretendRun) -> None:
    """Type a line more than the invoice has."""
    run.enter_line(INVOICE.lines[1])


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (change_typed_value, "70.00"),
        (change_label, "Notes"),
        (show_unknown_status, "1.00"),
        (show_value_in_title, "SHP-1001"),
        (lose_screen, "could not be read"),
        (add_line, "Fuel surcharge"),
    ],
)
def test_anything_that_cannot_be_matched_gives_no_steps(
    change: Callable[[PretendRun], None], reason: str
) -> None:
    """A value kept as it is would be typed into the next invoice's bill."""
    run: PretendRun = whole_run(INVOICE)
    change(run)
    with pytest.raises(StepError, match=re.escape(reason)):
        make_steps(INVOICE, run.record())


@pytest.mark.parametrize("field", ["Date Opened", "Billing ID", QUANTITY])
def test_a_field_that_was_never_filled_gives_no_steps(field: str) -> None:
    """GnuCash's own default was right for this invoice, but may be wrong for the next one."""
    run: PretendRun = whole_run(INVOICE)
    skipped: list[dict[str, Any]] = [
        action for action in run.actions if field in action["input"].values()
    ]
    # Only the last one, so that a value typed in another line does not count for this line.
    run.actions.remove(skipped[-1])
    # The key press after it would otherwise still show the value that was not typed.
    for action in run.actions:
        for moment in ("before", "after"):
            if action[moment]["status_bar"] == skipped[-1]["input"].get("text"):
                action[moment] = action[moment] | {"status_bar": field}
    with pytest.raises(StepError, match="never filled in|does not know"):
        make_steps(INVOICE, run.record())


def test_unknown_placeholder_is_refused() -> None:
    """An invoice with fewer lines must stop a replay, and never type the placeholder itself."""
    with pytest.raises(StepError, match="lines\\[2\\]"):
        fill_placeholders("{lines[2].quantity}", placeholder_values(INVOICE))
