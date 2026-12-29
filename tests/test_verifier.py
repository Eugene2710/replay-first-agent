"""Check that the verifier accepts a correct saved bill and catches every kind of wrong one.

The correct book was made by GnuCash's own library: see scripts/make_posted_book.py.
Each wrong book is that same file with one thing changed.
"""

import gzip
import re
from pathlib import Path

import pytest

from replay_agent.invoice import Invoice, load_invoices
from replay_agent.verifier import count_records, find_bill_problems, is_bill_in_book

PROJECT_PATH: Path = Path(__file__).parent.parent
POSTED_BOOK_PATH: Path = PROJECT_PATH / "tests" / "data" / "inv-203-posted.gnucash"
EMPTY_BOOK_PATH: Path = PROJECT_PATH / "samples" / "test-books.gnucash"
INVOICE: Invoice = load_invoices(PROJECT_PATH / "samples" / "invoices.json")[0]


def read_posted_book() -> str:
    """Return the correct book as text."""
    return gzip.decompress(POSTED_BOOK_PATH.read_bytes()).decode()


def cut_out(text: str, tag: str) -> str:
    """Return the first element with this tag, including the tag itself."""
    match: re.Match[str] | None = re.search(rf"<{tag}[ >].*?</{tag}>", text, re.DOTALL)
    assert match is not None
    return match.group()


def problems_after_change(folder: Path, old: str, new: str) -> list[str]:
    """Verify a copy of the correct book in which one piece of text was changed."""
    text: str = read_posted_book()
    # If the text were missing or repeated, the test would not be testing what it says.
    assert text.count(old) == 1
    book_path: Path = folder / "changed.gnucash"
    book_path.write_text(text.replace(old, new))
    return find_bill_problems(book_path, INVOICE)


def test_correct_bill_passes() -> None:
    """The bill GnuCash saved and posted matches the invoice."""
    assert find_bill_problems(POSTED_BOOK_PATH, INVOICE) == []


def test_missing_bill_is_caught() -> None:
    """The empty book has no bills."""
    assert find_bill_problems(EMPTY_BOOK_PATH, INVOICE) == [
        "expected exactly 1 bill for INV-203 or shipment SHP-1001, found 0"
    ]


@pytest.mark.parametrize(
    ("second_number", "second_shipment"),
    [
        ("INV-203", "SHP-1001"),
        # Either value may be mistyped on one of the two attempts.
        ("INV-230", "SHP-1001"),
        ("INV-203", "SHP-1010"),
        ("inv 203 ", "SHP-1010"),
        ("INV-230", "shp-1001 "),
    ],
)
def test_duplicate_bill_is_caught(tmp_path: Path, second_number: str, second_shipment: str) -> None:
    """A second bill counts if its number or its shipment is the same, however it was typed."""
    bill: str = cut_out(read_posted_book(), "gnc:GncInvoice")
    second_bill: str = bill.replace(">INV-203<", f">{second_number}<")
    second_bill = second_bill.replace(">SHP-1001<", f">{second_shipment}<")
    assert problems_after_change(tmp_path, bill, bill + second_bill) == [
        "expected exactly 1 bill for INV-203 or shipment SHP-1001, found 2"
    ]


@pytest.mark.parametrize(
    ("old", "new", "expected_problem"),
    [
        ("<invoice:id>INV-203<", "<invoice:id>INV-203 <", "bill number"),
        ("<invoice:id>INV-203<", "<invoice:id>INV-230<", "bill number"),
        ("<vendor:name>Example Harbour Freight<", "<vendor:name>Another Carrier<", "vendor"),
        ("<invoice:billing_id>SHP-1001<", "<invoice:billing_id>SHP-1002<", "shipment number"),
        ("<invoice:billing_id>SHP-1001</invoice:billing_id>", "", "shipment number"),
        ("<entry:description>Fuel surcharge<", "<entry:description>Fuel<", "line"),
        # The Action column stays empty, because the invoice has nothing for it.
        (
            "<entry:description>Fuel surcharge</entry:description>",
            "<entry:description>Fuel surcharge</entry:description><entry:action>x</entry:action>",
            "action",
        ),
        ("<entry:b-price>7000/100<", "<entry:b-price>7001/100<", "line"),
        # GnuCash leaves the price out of the file when it was never typed in.
        ("<entry:b-price>7000/100</entry:b-price>", "", "line"),
        ("<split:value>-45000/100<", "<split:value>-45001/100<", "posted amount"),
        # A credit note reduces what is owed, so its posted amount has the opposite sign.
        ("<split:value>-45000/100<", "<split:value>45000/100<", "posted amount"),
        # Tax included in a price sends part of the expense to a tax account instead.
        ("<split:value>45000/100<", "<split:value>41284/100<", "posted amount"),
        ("<act:name>Accounts Payable<", "<act:name>Old Payable<", "posted amount"),
    ],
)
def test_changed_field_is_caught(tmp_path: Path, old: str, new: str, expected_problem: str) -> None:
    """Every problem reported is about the one field that was changed."""
    problems: list[str] = problems_after_change(tmp_path, old, new)
    assert problems
    assert all(problem.startswith(expected_problem) for problem in problems)


@pytest.mark.parametrize(
    ("tag", "old", "new", "expected_problem"),
    [
        ("invoice:opened", "2026-12-22", "2026-12-21", "date"),
        ("invoice:currency", "USD", "SGD", "currency"),
        # The wrong year would put the cost in the wrong year's accounts.
        ("trn:date-posted", "2026-12-22", "2025-12-22", "posting date"),
        ("gnc:GncEntry", "1/1", "2/1", "line"),
    ],
)
def test_changed_field_inside_a_section_is_caught(
    tmp_path: Path, tag: str, old: str, new: str, expected_problem: str
) -> None:
    """The same check for values that appear in several places in the file."""
    section: str = cut_out(read_posted_book(), tag)
    problems: list[str] = problems_after_change(tmp_path, section, section.replace(old, new))
    assert problems
    assert all(problem.startswith(expected_problem) for problem in problems)


def test_wrong_expense_account_is_caught(tmp_path: Path) -> None:
    """The account is wrong on both lines, and so in the posted amounts."""
    problems: list[str] = problems_after_change(tmp_path, "<act:name>Freight<", "<act:name>Travel<")
    assert any(problem.startswith("line missing") for problem in problems)
    assert "posted amount for Expenses:Freight is 0, expected 450.00" in problems


def test_unposted_bill_is_caught(tmp_path: Path) -> None:
    """A bill that was saved but never posted does not count as entered."""
    bill: str = cut_out(read_posted_book(), "gnc:GncInvoice")
    unposted_bill: str = bill
    for tag in ("invoice:posted", "invoice:posttxn", "invoice:postlot", "invoice:postacc"):
        unposted_bill = unposted_bill.replace(cut_out(bill, tag), "")
    assert problems_after_change(tmp_path, bill, unposted_bill) == ["the bill is not posted"]


def test_missing_line_is_caught(tmp_path: Path) -> None:
    """One of the two lines was never saved."""
    line: str = cut_out(read_posted_book(), "gnc:GncEntry")
    problems: list[str] = problems_after_change(tmp_path, line, "")
    assert len(problems) == 1
    assert problems[0].startswith("line missing")


def test_line_entered_twice_is_caught(tmp_path: Path) -> None:
    """Every expected line is there, but one of them appears twice."""
    line: str = cut_out(read_posted_book(), "gnc:GncEntry")
    problems: list[str] = problems_after_change(tmp_path, line, line + line)
    assert len(problems) == 1
    assert problems[0].startswith("line not on the invoice")


def test_unreadable_book_stops_with_an_error(tmp_path: Path) -> None:
    """A damaged file must never look like a passed check."""
    book_path: Path = tmp_path / "damaged.gnucash"
    book_path.write_text(read_posted_book()[:2000])
    with pytest.raises(SyntaxError):
        find_bill_problems(book_path, INVOICE)


def test_existing_bill_is_found_before_entering(tmp_path: Path) -> None:
    """A bill counts as already entered even when its number was mistyped."""
    assert not is_bill_in_book(EMPTY_BOOK_PATH, INVOICE)
    assert is_bill_in_book(POSTED_BOOK_PATH, INVOICE)
    book_path: Path = tmp_path / "mistyped.gnucash"
    book_path.write_text(read_posted_book().replace("<invoice:id>INV-203<", "<invoice:id>INV-230<"))
    assert is_bill_in_book(book_path, INVOICE)


def test_entering_a_bill_adds_one_bill_and_one_transaction() -> None:
    """Counting before and after shows stray records that no search by number would find."""
    before: dict[str, int] = count_records(EMPTY_BOOK_PATH)
    after: dict[str, int] = count_records(POSTED_BOOK_PATH)
    added: dict[str, int] = {kind: after[kind] - before[kind] for kind in after}
    assert added == {"bill": 1, "transaction": 1, "account": 0}
