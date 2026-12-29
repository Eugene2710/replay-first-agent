"""Checks before and after entering a bill, the same for every approach being compared."""

from pathlib import Path

from replay_agent.invoice import Invoice
from replay_agent.rules import find_dispute_reasons
from replay_agent.verifier import count_records, find_bill_problems, is_bill_in_book

# Posting a bill writes one transaction. Entering it must not create an account.
EXPECTED_NEW_RECORDS: dict[str, int] = {"bill": 1, "transaction": 1, "account": 0}

# The currency of the test book.
BOOK_CURRENCY: str = "USD"


class EntryError(Exception):
    """The bill was refused before it was entered, or the saved bill is wrong."""


class DisputeError(EntryError):
    """The invoice itself is wrong, so a person has to talk to the carrier."""


def check_price(invoice: Invoice) -> None:
    """Raise if the invoice does not charge exactly what was agreed. Needs no GnuCash."""
    reasons: list[str] = find_dispute_reasons(invoice)
    if reasons:
        raise DisputeError(f"{invoice.invoice_number} is disputed: {'; '.join(reasons)}")


def check_may_enter(invoice: Invoice, book_path: Path, has_unsaved_changes: bool) -> None:
    """Raise unless the price is right, the bill can be entered and it is not in the book yet."""
    check_price(invoice)
    # GnuCash posts in the book's own currency without a warning. The verifier would notice, but
    # only after the wrong bill has been saved.
    if invoice.currency != BOOK_CURRENCY:
        raise EntryError(
            f"{invoice.invoice_number} is in {invoice.currency}, but the book is in {BOOK_CURRENCY}"
        )
    # The program that types takes a minus sign for an option and fails, which would leave a
    # half-entered bill on the screen.
    for line in invoice.lines:
        if line.quantity < 0 or line.unit_price < 0:
            raise EntryError(f"the line {line.description} has a negative amount")
    # GnuCash accepts the same bill number twice without a warning.
    if is_bill_in_book(book_path, invoice):
        raise EntryError(f"{invoice.invoice_number} is already in the book")
    # A bill left on the screen by a stopped run is not in the file, so the check above misses it.
    if has_unsaved_changes:
        raise EntryError("GnuCash has unsaved changes, so a person must look at them first")


def find_entry_problems(
    invoice: Invoice, book_path: Path, records_before: dict[str, int]
) -> list[str]:
    """Return everything wrong with the saved book after an entry. Empty means verified."""
    problems: list[str] = find_bill_problems(book_path, invoice)
    # A correct bill says nothing about what else was saved, such as an entry typed in a register.
    added: dict[str, int] = _count_added(book_path, records_before)
    for kind, expected in EXPECTED_NEW_RECORDS.items():
        if added[kind] != expected:
            problems.append(f"{added[kind]} {kind}s were added instead of {expected}")
    return problems


def count_wrong_entries(invoice: Invoice, book_path: Path, records_before: dict[str, int]) -> int:
    """Return how many wrong entries were saved. A correct bill beside them does not count."""
    added: dict[str, int] = _count_added(book_path, records_before)
    was_changed: bool = any(added.values())
    if not was_changed or not find_entry_problems(invoice, book_path, records_before):
        return 0
    correct_bills: int = 0 if find_bill_problems(book_path, invoice) else 1
    # At least one, because the wrong record may be something other than a bill.
    return max(1, added["bill"] - correct_bills)


def _count_added(book_path: Path, records_before: dict[str, int]) -> dict[str, int]:
    """Return how many records of each kind were added since the first count."""
    after: dict[str, int] = count_records(book_path)
    return {kind: after[kind] - records_before[kind] for kind in after}
