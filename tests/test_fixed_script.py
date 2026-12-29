"""Enter whole bills in the real GnuCash with the fixed script, and check the saved file.

Run inside the container: docker compose exec desktop pytest tests/test_fixed_script.py
"""

import subprocess
from pathlib import Path

import pytest

from replay_agent import desktop
from replay_agent.enter_bill import run_script
from replay_agent.fixed_script import operate_gnucash
from replay_agent.gnucash_screen import GnuCashScreen
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.run_log import RunRecord
from replay_agent.verifier import count_records, find_bill_problems

pytestmark = pytest.mark.desktop

ALLOWED_INVOICE, DISPUTED_INVOICE = load_invoices(Path("samples/invoices.json"))[:2]
BOOK_PATH: Path = Path.home() / "book" / "test-books.gnucash"


@pytest.fixture(autouse=True)
def fresh_book() -> None:
    """Start every test with GnuCash open on a fresh book."""
    subprocess.run(["open-fresh-book"], check=True)
    desktop.click("Tip Of The Day", "push button", "Close")


def enter(invoice: Invoice) -> RunRecord:
    """Run the fixed script and return its record."""
    return run_script(invoice, BOOK_PATH, GnuCashScreen(), operate_gnucash)


@pytest.mark.parametrize("attempt", range(1, 6))
def test_whole_bill_is_entered_and_verified(attempt: int) -> None:
    """The finish check of this step: five out of five, each from a fresh book."""
    record: RunRecord = enter(ALLOWED_INVOICE)
    assert record.success, record.stop_reason
    assert (record.approach, record.outcome) == ("script only", "entered")
    assert record.wrong_entries == 0
    assert record.seconds > 0
    # Verified again here, so that the test does not rely on the record.
    assert find_bill_problems(BOOK_PATH, ALLOWED_INVOICE) == []
    assert count_records(BOOK_PATH)["bill"] == 1


def test_disputed_invoice_is_never_entered() -> None:
    """INV-204 costs more than was agreed, so GnuCash must not be touched."""
    record: RunRecord = enter(DISPUTED_INVOICE)
    assert record.outcome == "disputed"
    assert "the agreed price is 450.00" in record.stop_reason
    assert count_records(BOOK_PATH)["bill"] == 0
    assert not desktop.has_unsaved_changes()


def test_same_invoice_is_not_entered_twice() -> None:
    """GnuCash accepts a repeated number without a warning, so the script has to refuse it."""
    assert enter(ALLOWED_INVOICE).success
    book_after_first_run: bytes = BOOK_PATH.read_bytes()
    assert "already in the book" in enter(ALLOWED_INVOICE).stop_reason
    assert BOOK_PATH.read_bytes() == book_after_first_run
    assert not desktop.has_unsaved_changes()


def test_lost_key_press_stops_before_posting(monkeypatch: pytest.MonkeyPatch) -> None:
    """If 70.00 arrives as 7.00, the total on the screen is wrong and nothing is saved."""
    monkeypatch.setattr(desktop, "TIMEOUT_SECONDS", 3)
    type_text = desktop.type_text

    def lose_a_key(text: str) -> None:
        type_text("7.00" if text == "70.00" else text)

    monkeypatch.setattr(desktop, "type_text", lose_a_key)
    record: RunRecord = enter(ALLOWED_INVOICE)
    assert not record.success
    assert "'Total:' shows '$387.00'" in record.stop_reason
    assert record.wrong_entries == 0
    assert count_records(BOOK_PATH)["bill"] == 0

    # The half-entered bill is only on the screen, where the file cannot show it.
    assert "unsaved changes" in enter(ALLOWED_INVOICE).stop_reason
