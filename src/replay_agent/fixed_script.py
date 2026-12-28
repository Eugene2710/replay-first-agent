"""Enter one whole bill with fixed steps and no model: the "script only" approach.

The order of the steps never changes. When the screen is not as expected the script stops,
because it has no way to work out what to do instead.
"""

from pathlib import Path

from replay_agent import desktop
from replay_agent.invoice import Invoice
from replay_agent.rules import find_dispute_reasons
from replay_agent.verifier import (
    PAYABLE_ACCOUNT,
    count_bills,
    find_bill_problems,
    is_bill_in_book,
)

MAIN_WINDOW: str = "- GnuCash"
NEW_BILL_WINDOW: str = "New Bill"
POST_WINDOW: str = "Question"


class EntryError(Exception):
    """The bill was refused before it was entered, or the saved bill is wrong."""


def enter_invoice(invoice: Invoice, book_path: Path) -> None:
    """Enter, post, save and verify one bill in the book that is open in GnuCash."""
    _check_may_enter(invoice, book_path)
    bills_before: int = count_bills(book_path)

    _create_bill(invoice)
    _enter_lines(invoice)
    # Posting is hard to undo, so this is the last chance to notice a mistyped line.
    desktop.wait_for_amount(MAIN_WINDOW, "Total:", f"${invoice.total_charged:,.2f}")
    _post_bill(invoice)
    desktop.click(MAIN_WINDOW, "push button", "Save")
    desktop.wait_until_saved()

    problems: list[str] = find_bill_problems(book_path, invoice)
    # Counting also shows a stray bill whose number and shipment are both wrong.
    bills_added: int = count_bills(book_path) - bills_before
    if bills_added != 1:
        problems.append(f"{bills_added} bills were added instead of 1")
    if problems:
        raise EntryError(f"{invoice.invoice_number} was saved wrongly: {'; '.join(problems)}")


def _check_may_enter(invoice: Invoice, book_path: Path) -> None:
    """Raise unless the price is right and the bill is not in the book yet."""
    reasons: list[str] = find_dispute_reasons(invoice)
    if reasons:
        raise EntryError(f"{invoice.invoice_number} is disputed: {'; '.join(reasons)}")
    # GnuCash accepts the same bill number twice without a warning.
    if is_bill_in_book(book_path, invoice):
        raise EntryError(f"{invoice.invoice_number} is already in the book")
    # A bill left on the screen by a stopped run is not in the file, so the check above misses it.
    desktop.wait_for_window(MAIN_WINDOW)
    if desktop.has_unsaved_changes():
        raise EntryError("GnuCash has unsaved changes, so a person must look at them first")


def _create_bill(invoice: Invoice) -> None:
    """Fill in the New Bill window and open the bill."""
    desktop.click(MAIN_WINDOW, "menu item", "New Bill…")
    desktop.fill_box(NEW_BILL_WINDOW, "Bill ID", invoice.invoice_number)
    desktop.fill_hidden_box(NEW_BILL_WINDOW, "Date Opened", invoice.invoice_date.isoformat())
    desktop.choose_suggestion(NEW_BILL_WINDOW, "Vendor", invoice.vendor)
    desktop.fill_box(NEW_BILL_WINDOW, "Billing ID", invoice.shipment_number)
    desktop.click(NEW_BILL_WINDOW, "push button", "OK")
    desktop.wait_for_window(f"Edit Bill - {invoice.invoice_number}")


def _enter_lines(invoice: Invoice) -> None:
    """Type every line into the grid, which can only be operated by keyboard."""
    for line in invoice.lines:
        # The text that the status bar shows for each column, and what to type there.
        columns: list[tuple[str, str]] = [
            ("Enter the Entry Description", line.description),
            ("Enter the type of Entry", ""),
            (
                "Enter the income/expense account for the Entry, or choose one from the list",
                line.account,
            ),
            ("Enter the Quantity of units for this Entry", str(line.quantity)),
            ("Enter the unit-Price for this Entry", str(line.unit_price)),
        ]
        for status_bar_text, value in columns:
            desktop.press_key("Tab")
            # The cells cannot be read, so this is the only proof of where the text will go.
            desktop.wait_for_status_bar(MAIN_WINDOW, status_bar_text)
            if value:
                desktop.type_text(value)
        desktop.press_key("Return")


def _post_bill(invoice: Invoice) -> None:
    """Post the bill on the invoice date, to the account for money owed to vendors."""
    desktop.choose_menu_item(MAIN_WINDOW, "Edit", "Post Bill")
    desktop.fill_hidden_box(POST_WINDOW, "Post Date", invoice.invoice_date.isoformat())
    account: str = desktop.read_box(POST_WINDOW, "Post to Account")
    if account != PAYABLE_ACCOUNT:
        raise EntryError(f"GnuCash would post to '{account}', expected '{PAYABLE_ACCOUNT}'")
    desktop.click(POST_WINDOW, "push button", "OK")
    # GnuCash calls a posted bill 'View Bill', because it can no longer be edited.
    desktop.wait_for_window(f"View Bill - {invoice.invoice_number}")
