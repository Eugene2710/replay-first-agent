"""Compare the bill saved in a GnuCash file with the invoice it came from.

Reads only the file, never the screen: the screen can show a value that was not saved.
"""

import gzip
import xml.etree.ElementTree as ElementTree
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from replay_agent.invoice import Invoice, InvoiceLine

NAMESPACES: dict[str, str] = {
    "gnc": "http://www.gnucash.org/XML/gnc",
    "act": "http://www.gnucash.org/XML/act",
    "trn": "http://www.gnucash.org/XML/trn",
    "split": "http://www.gnucash.org/XML/split",
    "ts": "http://www.gnucash.org/XML/ts",
    "cmdty": "http://www.gnucash.org/XML/cmdty",
    "invoice": "http://www.gnucash.org/XML/invoice",
    "entry": "http://www.gnucash.org/XML/entry",
    "vendor": "http://www.gnucash.org/XML/vendor",
    "owner": "http://www.gnucash.org/XML/owner",
}
# Where GnuCash records what is owed to vendors in the test book.
PAYABLE_ACCOUNT: str = "Liabilities:Accounts Payable"


def find_bill_problems(book_path: Path, invoice: Invoice) -> list[str]:
    """Return every difference between the saved bill and the invoice. Empty means verified."""
    book: ElementTree.Element = _load_book(book_path)
    bills: list[ElementTree.Element] = _find_matching_bills(book, invoice)
    # With no bill, or with two, there is no single record to compare.
    if len(bills) != 1:
        return [
            f"expected exactly 1 bill for {invoice.invoice_number}"
            f" or shipment {invoice.shipment_number}, found {len(bills)}"
        ]
    bill: ElementTree.Element = bills[0]

    return (
        _find_field_problems(book, bill, invoice)
        + _find_line_problems(book, bill, invoice)
        + _find_posting_problems(book, bill, invoice)
    )


def is_bill_in_book(book_path: Path, invoice: Invoice) -> bool:
    """Tell whether the saved book already holds a bill for this invoice."""
    return len(_find_matching_bills(_load_book(book_path), invoice)) > 0


def count_records(book_path: Path) -> dict[str, int]:
    """Return how many bills, transactions and accounts the saved book holds."""
    book: ElementTree.Element = _load_book(book_path)
    tags: dict[str, str] = {
        "bill": "GncInvoice",
        "transaction": "transaction",
        "account": "account",
    }
    return {kind: len(_find_all(book, tag)) for kind, tag in tags.items()}


def _find_matching_bills(book: ElementTree.Element, invoice: Invoice) -> list[ElementTree.Element]:
    """Return every bill that has the invoice's number or its shipment."""
    # Look for the shipment as well as the number. If a first attempt was posted with a mistyped
    # number, the money would be owed twice, and the second attempt alone would look correct.
    return [
        bill
        for bill in _find_all(book, "GncInvoice")
        if _simplify(_text(bill, "invoice:id")) == _simplify(invoice.invoice_number)
        or _simplify(_text(bill, "invoice:billing_id")) == _simplify(invoice.shipment_number)
    ]


def _find_field_problems(
    book: ElementTree.Element, bill: ElementTree.Element, invoice: Invoice
) -> list[str]:
    """Compare the values that appear once on a bill."""
    vendor_names: dict[str, str] = {
        _text(vendor, "vendor:guid"): _text(vendor, "vendor:name")
        for vendor in _find_all(book, "GncVendor")
    }
    # A value missing from the file is read as empty text, which no invoice value can equal.
    comparisons: list[tuple[str, str, str]] = [
        ("bill number", _text(bill, "invoice:id"), invoice.invoice_number),
        ("vendor", vendor_names.get(_text(bill, "invoice:owner/owner:id"), ""), invoice.vendor),
        ("shipment number", _text(bill, "invoice:billing_id"), invoice.shipment_number),
        # GnuCash stores "2026-12-22 10:59:00 +0000". Only the day is on the invoice.
        ("date", _text(bill, "invoice:opened/ts:date")[:10], invoice.invoice_date.isoformat()),
        ("currency", _text(bill, "invoice:currency/cmdty:id"), invoice.currency),
    ]
    return [
        f"{field} is '{saved}', expected '{expected}'"
        for field, saved, expected in comparisons
        if saved != expected
    ]


def _find_line_problems(
    book: ElementTree.Element, bill: ElementTree.Element, invoice: Invoice
) -> list[str]:
    """Compare the lines in any order, because the file need not keep the screen's order."""
    bill_guid: str = _text(bill, "invoice:guid")
    entries: list[ElementTree.Element] = [
        entry for entry in _find_all(book, "GncEntry") if _text(entry, "entry:bill") == bill_guid
    ]
    # Counting, instead of checking that each line exists, also catches a line entered twice.
    saved: Counter[InvoiceLine] = Counter(
        # model_construct skips validation: a saved line may be wrong, and must be reported.
        InvoiceLine.model_construct(
            description=_text(entry, "entry:description"),
            account=_account_path(book, _text(entry, "entry:b-acct")),
            quantity=_to_decimal(_text(entry, "entry:qty")),
            unit_price=_to_decimal(_text(entry, "entry:b-price")),
        )
        for entry in entries
    )
    expected: Counter[InvoiceLine] = Counter(invoice.lines)
    return (
        [f"line missing: {_describe(line)}" for line in (expected - saved).elements()]
        + [f"line not on the invoice: {_describe(line)}" for line in (saved - expected).elements()]
        # The invoice has nothing for this column, so any text in it is a mistake.
        + [
            f"action is '{_text(entry, 'entry:action')}', expected none"
            for entry in entries
            if _text(entry, "entry:action")
        ]
    )


def _find_posting_problems(
    book: ElementTree.Element, bill: ElementTree.Element, invoice: Invoice
) -> list[str]:
    """Check that the bill is posted on the invoice date, with the right amount in each account."""
    if bill.find("invoice:posted", NAMESPACES) is None:
        return ["the bill is not posted"]
    # Money owed is stored as a negative amount in Accounts Payable. Comparing every account, and
    # not only that one, also catches tax that was split out of a price.
    expected: defaultdict[str, Decimal] = defaultdict(Decimal)
    expected[PAYABLE_ACCOUNT] -= invoice.total_charged
    for line in invoice.lines:
        expected[line.account] += line.quantity * line.unit_price

    problems: list[str] = []
    saved: defaultdict[str, Decimal] = defaultdict(Decimal)
    for transaction in _find_all(book, "transaction"):
        if _text(transaction, "trn:id") != _text(bill, "invoice:posttxn"):
            continue
        # This date decides which year the cost belongs to, and can differ from the bill's date.
        posting_date: str = _text(transaction, "trn:date-posted/ts:date")[:10]
        if posting_date != invoice.invoice_date.isoformat():
            problems.append(f"posting date is '{posting_date}', expected '{invoice.invoice_date}'")
        for split in transaction.iterfind("trn:splits/trn:split", NAMESPACES):
            account: str = _account_path(book, _text(split, "split:account"))
            saved[account] += _to_decimal(_text(split, "split:value"))
    return problems + [
        f"posted amount for {account} is {saved[account]}, expected {expected[account]}"
        for account in sorted(saved.keys() | expected.keys())
        if saved[account] != expected[account]
    ]


def _load_book(book_path: Path) -> ElementTree.Element:
    """Return the parsed book. GnuCash may or may not compress its files."""
    raw: bytes = book_path.read_bytes()
    is_compressed: bool = raw[:2] == b"\x1f\x8b"
    return ElementTree.fromstring(gzip.decompress(raw) if is_compressed else raw)


def _find_all(book: ElementTree.Element, tag: str) -> list[ElementTree.Element]:
    """Return every record of one kind in the book."""
    return list(book.iter(f"{{{NAMESPACES['gnc']}}}{tag}"))


def _text(element: ElementTree.Element, path: str) -> str:
    """Return the text at this path, or empty text when it is missing."""
    return element.findtext(path, "", NAMESPACES)


def _simplify(identifier: str) -> str:
    """Keep only letters and digits, in lower case, so that 'inv 203' and 'INV-203' are equal."""
    return "".join(character for character in identifier if character.isalnum()).casefold()


def _to_decimal(fraction: str) -> Decimal:
    """Convert GnuCash's 'numerator/denominator' text to an exact Decimal."""
    # GnuCash leaves out a value that was never entered. Zero then shows up as a difference.
    numerator, denominator = (fraction or "0/1").split("/")
    return Decimal(numerator) / Decimal(denominator)


def _account_path(book: ElementTree.Element, account_guid: str) -> str:
    """Return an account's full name, such as 'Expenses:Freight'."""
    accounts: dict[str, ElementTree.Element] = {
        _text(account, "act:id"): account for account in _find_all(book, "account")
    }
    names: list[str] = []
    account: ElementTree.Element | None = accounts.get(account_guid)
    # The root account holds all others and is not part of the name GnuCash shows.
    while account is not None and _text(account, "act:type") != "ROOT":
        names.insert(0, _text(account, "act:name"))
        account = accounts.get(_text(account, "act:parent"))
    return ":".join(names)


def _describe(line: InvoiceLine) -> str:
    """Return a line in a form that is easy to read in a report."""
    return f"{line.description}, {line.account}, {line.quantity} x {line.unit_price}"
