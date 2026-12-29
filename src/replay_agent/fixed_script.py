"""Enter one whole bill with fixed steps and no model: the "script only" approach.

The order of the steps never changes. When the screen is not as expected the script stops,
because it has no way to work out what to do instead. The checks before and after are not here:
run_script in enter_bill.py does them, in the same way as for the other approaches.
"""

from replay_agent import desktop
from replay_agent.entry_checks import EntryError
from replay_agent.invoice import Invoice
from replay_agent.verifier import PAYABLE_ACCOUNT

MAIN_WINDOW: str = "- GnuCash"
NEW_BILL_WINDOW: str = "New Bill"
POST_WINDOW: str = "Question"


def operate_gnucash(invoice: Invoice) -> None:
    """Enter, post and save one bill in the book that is open in GnuCash."""
    _create_bill(invoice)
    _enter_lines(invoice)
    # Posting is hard to undo, so this is the last chance to notice a mistyped line.
    desktop.wait_for_amount(MAIN_WINDOW, "Total:", f"${invoice.total_charged:,.2f}")
    _post_bill(invoice)
    desktop.click(MAIN_WINDOW, "push button", "Save")
    desktop.wait_until_saved()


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
