"""Turn the carrier's invoice page into an invoice, exactly or not at all.

The verifier compares the saved bill with the invoice that was read here. A value that is misread
here would therefore pass every later check, so anything unexpected raises PageError.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from replay_agent.invoice import AgreedPrice, Invoice, InvoiceLine

DETAILS_TABLE: str = "Invoice details"
CHARGES_TABLE: str = "Charges"
CHARGES_HEADER: list[str] = ["Description", "Quantity", "Unit price", "Amount"]

# [0-9] and not \d, which also accepts the digits of other scripts.
AMOUNT: str = r"(0|[1-9][0-9]*)\.[0-9]{2}"
WHOLE_NUMBER: str = r"[1-9][0-9]*"
# One line, without a space at either end.
TEXT: str = r"\S(.*\S)?"
DETAIL_FORMATS: dict[str, str] = {
    "Invoice number": TEXT,
    "Carrier": TEXT,
    "Shipment number": TEXT,
    "Invoice date": r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
    "Currency": r"[A-Z]{3}",
    "Total charged": AMOUNT,
}


class PageError(Exception):
    """The page is not exactly as expected, so nothing on it is used."""


@dataclass(frozen=True)
class PageText:
    """What a person can see on a page: its title, and each table with its caption and rows."""

    title: str
    tables: list[tuple[str, list[list[str]]]]


def read_invoice(
    page: PageText, invoice_number: str, agreed_prices: dict[str, AgreedPrice]
) -> Invoice:
    """Return the invoice on the page, with the agreed price and the account from our records."""
    captions: list[str] = [caption for caption, _ in page.tables]
    if sorted(captions) != sorted([DETAILS_TABLE, CHARGES_TABLE]):
        raise PageError(f"the tables are {captions}, not '{DETAILS_TABLE}' and '{CHARGES_TABLE}'")
    tables: dict[str, list[list[str]]] = dict(page.tables)
    details: dict[str, str] = _read_details(tables[DETAILS_TABLE])
    if details["Invoice number"] != invoice_number:
        raise PageError(f"the page shows {details['Invoice number']}, not {invoice_number}")
    expected_title: str = f"Invoice {invoice_number} - {details['Carrier']}"
    if page.title != expected_title:
        raise PageError(f"the title is '{page.title}', not '{expected_title}'")
    shipment_number: str = details["Shipment number"]
    if shipment_number not in agreed_prices:
        raise PageError(f"there is no agreed price for shipment {shipment_number}")
    ours: AgreedPrice = agreed_prices[shipment_number]
    return Invoice(
        invoice_number=invoice_number,
        vendor=details["Carrier"],
        shipment_number=shipment_number,
        invoice_date=_read_date(details["Invoice date"]),
        currency=details["Currency"],
        lines=_read_lines(tables[CHARGES_TABLE], ours.account),
        total_charged=Decimal(details["Total charged"]),
        agreed_price=ours.agreed_price,
    )


def _read_details(rows: list[list[str]]) -> dict[str, str]:
    """Return the value of each field, which must all be there exactly once, and no others."""
    details: dict[str, str] = {}
    for row in rows:
        if len(row) != 2:
            raise PageError(f"expected a name and a value, not {row}")
        name, value = row
        if name not in DETAIL_FORMATS:
            # It could change what is owed, such as a discount.
            raise PageError(f"the field '{name}' is not known")
        if name in details:
            raise PageError(f"the field '{name}' is there more than once")
        details[name] = _expect_format(name, value, DETAIL_FORMATS[name])
    missing: list[str] = [name for name in DETAIL_FORMATS if name not in details]
    if missing:
        raise PageError(f"these fields are missing: {', '.join(missing)}")
    return details


def _read_lines(rows: list[list[str]], account: str) -> tuple[InvoiceLine, ...]:
    """Return the charges, after checking each amount."""
    if len(rows) < 2 or rows[0] != CHARGES_HEADER:
        raise PageError(f"expected the columns {CHARGES_HEADER} and at least one charge")
    lines: list[InvoiceLine] = []
    for row in rows[1:]:
        if len(row) != len(CHARGES_HEADER):
            raise PageError(f"a charge has {len(row)} columns, not {len(CHARGES_HEADER)}: {row}")
        description: str = _expect_format("Description", row[0], TEXT)
        quantity: Decimal = Decimal(_expect_format("Quantity", row[1], WHOLE_NUMBER))
        unit_price: Decimal = Decimal(_expect_format("Unit price", row[2], AMOUNT))
        amount: Decimal = Decimal(_expect_format("Amount", row[3], AMOUNT))
        # Three numbers that must fit together, so one that was misread is noticed here.
        if quantity * unit_price != amount:
            raise PageError(f"{quantity} x {unit_price} is not {amount} for '{description}'")
        lines.append(
            InvoiceLine(
                description=description, account=account, quantity=quantity, unit_price=unit_price
            )
        )
    return tuple(lines)


def _read_date(text: str) -> date:
    """Return the date, which can have the right format and still not exist."""
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise PageError(f"the Invoice date '{text}' does not exist") from error


def _expect_format(name: str, value: str, pattern: str) -> str:
    """Return the value if it is written exactly as expected."""
    if re.fullmatch(pattern, value) is None:
        raise PageError(f"'{value}' is not in the expected format for {name}")
    return value
