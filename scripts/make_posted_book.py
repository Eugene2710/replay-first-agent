"""Create tests/data/inv-203-posted.gnucash with GnuCash's own library, not by writing XML by hand.

Needs the python3-gnucash package, so run it in a throwaway container, from the project folder:

    docker run --rm --user root --volume "$PWD:/project" replay-first-agent-desktop sh -c \
        "apt-get update && apt-get install --yes python3-gnucash \
         && python3 scripts/make_posted_book.py"
"""

import json
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from gnucash import GncNumeric, Session, SessionOpenMode
from gnucash.gnucash_business import Bill, Entry

PROJECT_PATH: Path = Path(__file__).parent.parent
EMPTY_BOOK_PATH: Path = PROJECT_PATH / "samples" / "test-books.gnucash"
POSTED_BOOK_PATH: Path = PROJECT_PATH / "tests" / "data" / "inv-203-posted.gnucash"


def main() -> None:
    """Enter and post INV-203 in a copy of the empty test book."""
    invoices = json.loads((PROJECT_PATH / "samples" / "invoices.json").read_text())
    invoice = next(item for item in invoices if item["invoice_number"] == "INV-203")
    # GnuCash's own window stores a bill's date at 10:59 UTC, so do the same here.
    invoice_date = datetime.fromisoformat(invoice["invoice_date"]).replace(hour=10, minute=59)

    # Work in a temporary folder, because GnuCash leaves backups and logs beside the book.
    with tempfile.TemporaryDirectory() as folder:
        book_path = Path(folder) / "book.gnucash"
        shutil.copyfile(EMPTY_BOOK_PATH, book_path)
        session = Session(f"xml://{book_path}", SessionOpenMode.SESSION_NORMAL_OPEN)
        book = session.book
        root = book.get_root_account()
        currency = book.get_table().lookup("CURRENCY", invoice["currency"])
        vendor = book.VendorLookupByID("V-001")

        bill = Bill(book, invoice["invoice_number"], currency, vendor, invoice_date)
        bill.SetBillingID(invoice["shipment_number"])
        for line in invoice["lines"]:
            account = root
            for account_name in line["account"].split(":"):
                account = account.lookup_by_name(account_name)
            entry = Entry(book, bill, invoice_date)
            entry.SetDescription(line["description"])
            entry.SetBillAccount(account)
            entry.SetQuantity(GncNumeric(line["quantity"]))
            entry.SetBillPrice(GncNumeric(line["unit_price"]))
        payable = root.lookup_by_name("Liabilities").lookup_by_name("Accounts Payable")
        bill.PostToAccount(payable, invoice_date, invoice_date, "", True, False)

        session.save()
        session.end()
        shutil.copyfile(book_path, POSTED_BOOK_PATH)


if __name__ == "__main__":
    main()
