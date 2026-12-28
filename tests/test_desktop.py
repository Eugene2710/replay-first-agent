"""Check that code can operate the real GnuCash window, and that it stops when it is unsure.

Run inside the container: docker compose exec desktop pytest tests/test_desktop.py
"""

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from replay_agent import desktop
from replay_agent.desktop import DesktopError
from replay_agent.invoice import Invoice, load_invoices

pytestmark = pytest.mark.desktop

INVOICE: Invoice = load_invoices(Path("samples/invoices.json"))[0]
MAIN_WINDOW: str = "- GnuCash"
NEW_BILL_WINDOW: str = "New Bill"
STATUS_BAR_TEXTS: list[str] = [
    "Enter the Entry Description",
    "Enter the type of Entry",
    "Enter the income/expense account for the Entry, or choose one from the list",
    "Enter the Quantity of units for this Entry",
    "Enter the unit-Price for this Entry",
]


@pytest.fixture(autouse=True)
def new_bill_window() -> Iterator[None]:
    """Start every test from a fresh book with an empty New Bill window open."""
    subprocess.run(["open-fresh-book"], check=True)
    desktop.click("Tip Of The Day", "push button", "Close")
    desktop.click(MAIN_WINDOW, "menu item", "New Bill…")
    yield


@pytest.fixture
def short_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give up sooner in tests that expect a failure."""
    monkeypatch.setattr(desktop, "TIMEOUT_SECONDS", 2)


def test_bill_window_is_filled_correctly() -> None:
    """Every value lands in its own box, although choosing the vendor moves the form."""
    shipment_top_before: int = desktop.find_box(NEW_BILL_WINDOW, "Billing ID").top
    desktop.fill_box(NEW_BILL_WINDOW, "Bill ID", INVOICE.invoice_number)
    desktop.fill_hidden_box(NEW_BILL_WINDOW, "Date Opened", INVOICE.invoice_date.isoformat())
    desktop.choose_suggestion(NEW_BILL_WINDOW, "Vendor", INVOICE.vendor)
    desktop.fill_box(NEW_BILL_WINDOW, "Billing ID", INVOICE.shipment_number)

    # If the form had not moved, this test would not prove that moving is handled.
    assert desktop.find_box(NEW_BILL_WINDOW, "Billing ID").top > shipment_top_before
    # Read everything again at the end: a later step could have changed an earlier box.
    assert desktop.read_box(NEW_BILL_WINDOW, "Bill ID") == "INV-203"
    assert desktop.read_hidden_box(NEW_BILL_WINDOW, "Date Opened") == "2026-12-22"
    assert desktop.read_box(NEW_BILL_WINDOW, "Vendor") == "Example Harbour Freight"
    assert desktop.read_box(NEW_BILL_WINDOW, "Billing ID") == "SHP-1001"

    desktop.click(NEW_BILL_WINDOW, "push button", "OK")
    desktop.find_box("Edit Bill - INV-203", "Billing ID")
    for text in STATUS_BAR_TEXTS:
        desktop.press_key("Tab")
        desktop.wait_for_status_bar(MAIN_WINDOW, text)


def test_missing_control_is_an_error(short_wait: None) -> None:
    """Three dots instead of the single character '…' match nothing."""
    with pytest.raises(DesktopError, match="found 0"):
        desktop.click(MAIN_WINDOW, "menu item", "New Bill...")


def test_ambiguous_control_is_an_error(short_wait: None) -> None:
    """The window has two 'Select…' buttons, and nothing says which one is meant."""
    with pytest.raises(DesktopError, match="found 2"):
        desktop.click(NEW_BILL_WINDOW, "push button", "Select…")


def test_box_that_code_cannot_see_is_an_error(short_wait: None) -> None:
    """The date box is hidden from code, so another box must not be used in its place."""
    with pytest.raises(DesktopError, match="found 0"):
        desktop.find_box(NEW_BILL_WINDOW, "Date Opened")


def test_hidden_box_is_not_confused_with_the_next_column(short_wait: None) -> None:
    """In the opened bill, the box to the right of 'Date Opened' belongs to 'Billing ID'."""
    desktop.choose_suggestion(NEW_BILL_WINDOW, "Vendor", INVOICE.vendor)
    desktop.click(NEW_BILL_WINDOW, "push button", "OK")
    desktop.find_box("Edit Bill", "Billing ID")
    with pytest.raises(DesktopError, match="found 0"):
        desktop.find_box("Edit Bill", "Date Opened")


def test_changed_text_is_an_error(short_wait: None) -> None:
    """GnuCash replaces an impossible date without a message, so reading back must catch it."""
    with pytest.raises(DesktopError, match="holds '20.*expected '2026-13-45'"):
        desktop.fill_hidden_box(NEW_BILL_WINDOW, "Date Opened", "2026-13-45")


def test_unknown_vendor_is_an_error(short_wait: None) -> None:
    """With no suggestion to pick, the typed text alone must not count as a vendor."""
    with pytest.raises(DesktopError, match="no suggestion"):
        desktop.choose_suggestion(NEW_BILL_WINDOW, "Vendor", "Unknown Carrier")


def test_wrong_status_bar_is_an_error(short_wait: None) -> None:
    """The status bar is the only sign of where the next key press will go."""
    with pytest.raises(DesktopError, match="status bar"):
        desktop.wait_for_status_bar(MAIN_WINDOW, "Enter the Entry Description")
