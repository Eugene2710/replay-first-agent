"""Read one saved vendor bill from a GnuCash XML file, without opening GnuCash.

Usage: python check_bill.py test-books.gnucash INV-203
"""

import gzip
import sys
import xml.etree.ElementTree as ElementTree
from decimal import Decimal
from pathlib import Path

NAMESPACES: dict[str, str] = {
    "gnc": "http://www.gnucash.org/XML/gnc",
    "invoice": "http://www.gnucash.org/XML/invoice",
    "entry": "http://www.gnucash.org/XML/entry",
    "vendor": "http://www.gnucash.org/XML/vendor",
    "owner": "http://www.gnucash.org/XML/owner",
}


def load_book(book_path: Path) -> ElementTree.Element:
    """Return the parsed book. GnuCash may or may not compress its files."""
    raw: bytes = book_path.read_bytes()
    is_compressed: bool = raw[:2] == b"\x1f\x8b"
    return ElementTree.fromstring(gzip.decompress(raw) if is_compressed else raw)


def to_decimal(fraction: str) -> Decimal:
    """Convert GnuCash's 'numerator/denominator' text to an exact Decimal."""
    numerator, denominator = fraction.split("/")
    return Decimal(numerator) / Decimal(denominator)


def main(book_path: Path, bill_id: str) -> int:
    """Print the bill and return 0 when exactly one posted bill has this number."""
    root: ElementTree.Element = load_book(book_path)
    matches: list[ElementTree.Element] = [
        bill
        for bill in root.iter(f"{{{NAMESPACES['gnc']}}}GncInvoice")
        if bill.findtext("invoice:id", "", NAMESPACES).strip() == bill_id
    ]
    if len(matches) != 1:
        print(f"Expected exactly 1 bill numbered {bill_id}, found {len(matches)}")
        return 1
    bill: ElementTree.Element = matches[0]
    bill_guid: str = bill.findtext("invoice:guid", "", NAMESPACES)
    owner_guid: str = bill.findtext("invoice:owner/owner:id", "", NAMESPACES)
    for vendor in root.iter(f"{{{NAMESPACES['gnc']}}}GncVendor"):
        if vendor.findtext("vendor:guid", "", NAMESPACES) == owner_guid:
            print("Vendor:     ", vendor.findtext("vendor:name", "", NAMESPACES))
    print("Bill ID:    ", bill_id)
    print("Billing ID: ", bill.findtext("invoice:billing_id", "(empty)", NAMESPACES))
    total: Decimal = Decimal("0")
    for entry in root.iter(f"{{{NAMESPACES['gnc']}}}GncEntry"):
        if entry.findtext("entry:bill", "", NAMESPACES) != bill_guid:
            continue
        quantity: Decimal = to_decimal(entry.findtext("entry:qty", "0/1", NAMESPACES))
        price: Decimal = to_decimal(entry.findtext("entry:b-price", "0/1", NAMESPACES))
        total += quantity * price
        description: str = entry.findtext("entry:description", "", NAMESPACES)
        print(f"  Line: {description}: {quantity} x {price:.2f}")
    is_posted: bool = bill.find("invoice:posted", NAMESPACES) is not None
    print(f"Total:       {total:.2f}")
    print("Posted:     ", "yes" if is_posted else "no")
    return 0 if is_posted else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: python check_bill.py <book file> <bill number>")
    sys.exit(main(Path(sys.argv[1]), sys.argv[2]))
