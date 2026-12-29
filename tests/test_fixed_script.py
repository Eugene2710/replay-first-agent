"""Enter whole bills in the real GnuCash with the fixed script, and check the saved file.

Run inside the container: docker compose exec desktop pytest tests/test_fixed_script.py
"""

import subprocess
from pathlib import Path

import pytest

from replay_agent import desktop
from replay_agent.entry_checks import EntryError
from replay_agent.fixed_script import enter_invoice
from replay_agent.invoice import load_invoices
from replay_agent.verifier import count_records, find_bill_problems

pytestmark = pytest.mark.desktop

ALLOWED_INVOICE, DISPUTED_INVOICE = load_invoices(Path("samples/invoices.json"))[:2]
BOOK_PATH: Path = Path.home() / "book" / "test-books.gnucash"


@pytest.fixture(autouse=True)
def fresh_book() -> None:
    """Start every test with GnuCash open on a fresh book."""
    subprocess.run(["open-fresh-book"], check=True)
    desktop.click("Tip Of The Day", "push button", "Close")


@pytest.mark.parametrize("attempt", range(1, 6))
def test_whole_bill_is_entered_and_verified(attempt: int) -> None:
    """The finish check of this step: five out of five, each from a fresh book."""
    enter_invoice(ALLOWED_INVOICE, BOOK_PATH)
    # The script verifies its own work. Verify again here, so the test does not rely on that.
    assert find_bill_problems(BOOK_PATH, ALLOWED_INVOICE) == []
    assert count_records(BOOK_PATH)["bill"] == 1


def test_disputed_invoice_is_never_entered() -> None:
    """INV-204 costs more than was agreed, so GnuCash must not be touched."""
    with pytest.raises(EntryError, match="the agreed price is 450.00"):
        enter_invoice(DISPUTED_INVOICE, BOOK_PATH)
    assert count_records(BOOK_PATH)["bill"] == 0
    assert not desktop.has_unsaved_changes()


def test_same_invoice_is_not_entered_twice() -> None:
    """GnuCash accepts a repeated number without a warning, so the script has to refuse it."""
    enter_invoice(ALLOWED_INVOICE, BOOK_PATH)
    book_after_first_run: bytes = BOOK_PATH.read_bytes()
    with pytest.raises(EntryError, match="already in the book"):
        enter_invoice(ALLOWED_INVOICE, BOOK_PATH)
    assert BOOK_PATH.read_bytes() == book_after_first_run
    assert not desktop.has_unsaved_changes()


def test_lost_key_press_stops_before_posting(monkeypatch: pytest.MonkeyPatch) -> None:
    """If 70.00 arrives as 7.00, the total on the screen is wrong and nothing is saved."""
    monkeypatch.setattr(desktop, "TIMEOUT_SECONDS", 3)
    type_text = desktop.type_text

    def lose_a_key(text: str) -> None:
        type_text("7.00" if text == "70.00" else text)

    monkeypatch.setattr(desktop, "type_text", lose_a_key)
    with pytest.raises(desktop.DesktopError, match=r"'Total:' shows '\$387.00'"):
        enter_invoice(ALLOWED_INVOICE, BOOK_PATH)
    assert count_records(BOOK_PATH)["bill"] == 0

    # The half-entered bill is only on the screen, where the file cannot show it.
    with pytest.raises(EntryError, match="unsaved changes"):
        enter_invoice(ALLOWED_INVOICE, BOOK_PATH)
