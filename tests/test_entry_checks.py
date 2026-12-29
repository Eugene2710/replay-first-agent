"""Check what is reported when a run saves more in the book than the one correct bill."""

import gzip
from pathlib import Path

import pytest

from replay_agent.entry_checks import count_wrong_entries, find_entry_problems
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.verifier import count_records

PROJECT_PATH: Path = Path(__file__).parent.parent
EMPTY_BOOK_PATH: Path = PROJECT_PATH / "samples" / "test-books.gnucash"
POSTED_BOOK_PATH: Path = PROJECT_PATH / "tests" / "data" / "inv-203-posted.gnucash"
INVOICE: Invoice = load_invoices(PROJECT_PATH / "samples" / "invoices.json")[0]
BEFORE: dict[str, int] = count_records(EMPTY_BOOK_PATH)


def test_correct_entry_has_no_problems() -> None:
    """One bill and its posting are exactly what an entry should add."""
    assert find_entry_problems(INVOICE, POSTED_BOOK_PATH, BEFORE) == []
    assert count_wrong_entries(INVOICE, POSTED_BOOK_PATH, BEFORE) == 0


def test_nothing_saved_is_a_problem_but_not_a_wrong_entry() -> None:
    """A run that gave up left the book as it was."""
    assert find_entry_problems(INVOICE, EMPTY_BOOK_PATH, BEFORE) != []
    assert count_wrong_entries(INVOICE, EMPTY_BOOK_PATH, BEFORE) == 0


@pytest.mark.parametrize(
    ("record", "problem"),
    [
        ("<gnc:GncInvoice><invoice:id>X</invoice:id></gnc:GncInvoice>", "2 bills"),
        ("<gnc:transaction><trn:id>x</trn:id></gnc:transaction>", "2 transactions"),
        ("<gnc:account><act:name>SHP-1001</act:name></gnc:account>", "1 accounts"),
    ],
)
def test_stray_record_beside_a_correct_bill_is_caught(
    tmp_path: Path, record: str, problem: str
) -> None:
    """The bill itself is right, so comparing only the bill would call this a success."""
    text: str = gzip.decompress(POSTED_BOOK_PATH.read_bytes()).decode()
    book_path: Path = tmp_path / "stray.gnucash"
    book_path.write_text(text.replace("</gnc:book>", record + "</gnc:book>"))
    problems: list[str] = find_entry_problems(INVOICE, book_path, BEFORE)
    assert len(problems) == 1
    assert problem in problems[0]
    # The correct bill is not counted as wrong.
    assert count_wrong_entries(INVOICE, book_path, BEFORE) == 1
