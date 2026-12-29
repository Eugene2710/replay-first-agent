"""Check that an invoice page is read exactly, or not at all."""

import dataclasses
from decimal import Decimal
from pathlib import Path

import pytest

from replay_agent.invoice import AgreedPrice, Invoice, load_agreed_prices, load_invoices
from replay_agent.invoice_page import PageError, PageText, read_invoice

SAMPLES_PATH: Path = Path(__file__).parent.parent / "samples"
INVOICES: list[Invoice] = load_invoices(SAMPLES_PATH / "invoices.json")
AGREED: dict[str, AgreedPrice] = load_agreed_prices(SAMPLES_PATH / "agreed_prices.json")

DETAILS: list[list[str]] = [
    ["Invoice number", "INV-203"],
    ["Carrier", "Example Harbour Freight"],
    ["Shipment number", "SHP-1001"],
    ["Invoice date", "2026-12-22"],
    ["Currency", "USD"],
    ["Total charged", "450.00"],
]
CHARGES: list[list[str]] = [
    ["Description", "Quantity", "Unit price", "Amount"],
    ["Base freight, Singapore to Port Klang", "1", "380.00", "380.00"],
    ["Fuel surcharge", "1", "70.00", "70.00"],
]
PAGE: PageText = PageText(
    title="Invoice INV-203 - Example Harbour Freight",
    tables=[("Invoice details", DETAILS), ("Charges", CHARGES)],
)


def with_details(rows: list[list[str]]) -> PageText:
    """Return the page with other rows in its first table."""
    return dataclasses.replace(PAGE, tables=[("Invoice details", rows), ("Charges", CHARGES)])


def with_charges(rows: list[list[str]]) -> PageText:
    """Return the page with other rows in its second table."""
    return dataclasses.replace(PAGE, tables=[("Invoice details", DETAILS), ("Charges", rows)])


def test_correct_page_gives_the_invoice() -> None:
    """Our own records add the agreed price and the account."""
    assert read_invoice(PAGE, "INV-203", AGREED) == INVOICES[0]


def test_our_records_agree_with_the_sample_invoices() -> None:
    """The same facts are in two files, so they must not drift apart."""
    for invoice in INVOICES:
        ours: AgreedPrice = AGREED[invoice.shipment_number]
        assert ours.agreed_price == invoice.agreed_price
        assert {line.account for line in invoice.lines} == {ours.account}


@pytest.mark.parametrize("position", range(len(DETAILS)))
def test_missing_doubled_renamed_or_empty_field_is_refused(position: int) -> None:
    """Each field must be there exactly once, under the name we know."""
    label, value = DETAILS[position]
    others: list[list[str]] = DETAILS[:position] + DETAILS[position + 1 :]
    for rows in (
        others,
        [*DETAILS, [label, value]],
        [*DETAILS, [label, "9.99"]],
        [*others, [label + " (new)", value]],
        [*others, [label, ""]],
        [*others, [label]],
        [*others, [label, value, value]],
    ):
        with pytest.raises(PageError):
            read_invoice(with_details(rows), "INV-203", AGREED)


def test_unknown_field_is_refused() -> None:
    """A discount that we do not understand could change what is owed."""
    with pytest.raises(PageError, match="Discount"):
        read_invoice(with_details([*DETAILS, ["Discount", "10.00"]]), "INV-203", AGREED)


@pytest.mark.parametrize(
    ("label", "value"),
    [
        ("Total charged", "$450.00"),
        ("Total charged", "450"),
        ("Total charged", "450.0"),
        ("Total charged", "450,00"),
        ("Total charged", "1,450.00"),
        ("Total charged", "0450.00"),
        ("Total charged", "-450.00"),
        ("Total charged", "4.5e2"),
        ("Total charged", "٤٥٠.٠٠"),
        ("Total charged", "450.00\n"),
        ("Invoice date", "22/12/2026"),
        ("Invoice date", "2026-13-01"),
        ("Invoice date", "20261222"),
        ("Currency", "US dollars"),
        ("Currency", "usd"),
        ("Shipment number", "SHP-1001\nSHP-1002"),
        ("Carrier", " Example Harbour Freight"),
    ],
)
def test_value_in_another_format_is_refused(label: str, value: str) -> None:
    """Working out what was meant would be a guess."""
    rows: list[list[str]] = [[name, value if name == label else old] for name, old in DETAILS]
    with pytest.raises(PageError, match=label):
        read_invoice(with_details(rows), "INV-203", AGREED)


@pytest.mark.parametrize(
    "rows",
    [
        [],
        CHARGES[:1],
        CHARGES[1:],
        # The columns changed places. The values would still look like amounts.
        [["Description", "Unit price", "Quantity", "Amount"], *CHARGES[1:]],
        [[*CHARGES[0], "Tax"], *CHARGES[1:]],
        [*CHARGES, ["Fuel surcharge", "1", "70.00"]],
        [*CHARGES, ["Total", "", "", "450.00"]],
        [*CHARGES[:2], ["Fuel surcharge", "1.5", "70.00", "105.00"]],
        [*CHARGES[:2], ["Fuel surcharge", "0", "70.00", "0.00"]],
        # Quantity times price is not the amount, so one of the three was read wrongly.
        [*CHARGES[:2], ["Fuel surcharge", "1", "7.00", "70.00"]],
    ],
)
def test_unexpected_charges_are_refused(rows: list[list[str]]) -> None:
    """A line that is left out or misread would be entered wrongly."""
    with pytest.raises(PageError):
        read_invoice(with_charges(rows), "INV-203", AGREED)


@pytest.mark.parametrize(
    "tables",
    [
        [],
        PAGE.tables[:1],
        [*PAGE.tables, PAGE.tables[0]],
        [*PAGE.tables, ("Credits", [["Refund", "10.00"]])],
        [("Invoice details", DETAILS), ("Costs", CHARGES)],
    ],
)
def test_missing_doubled_or_unknown_table_is_refused(
    tables: list[tuple[str, list[list[str]]]],
) -> None:
    """The same rule for whole tables as for fields."""
    with pytest.raises(PageError):
        read_invoice(dataclasses.replace(PAGE, tables=tables), "INV-203", AGREED)


def test_page_of_another_invoice_is_refused() -> None:
    """Both the title and the number on the page must be the requested one."""
    with pytest.raises(PageError, match="INV-205"):
        read_invoice(PAGE, "INV-205", AGREED)
    other: PageText = dataclasses.replace(PAGE, title="Invoice INV-205 - Example Harbour Freight")
    with pytest.raises(PageError, match="INV-203"):
        read_invoice(other, "INV-205", AGREED)


def test_shipment_without_an_agreed_price_is_refused() -> None:
    """There is nothing to compare the charge with."""
    with pytest.raises(PageError, match="no agreed price for shipment SHP-1001"):
        read_invoice(PAGE, "INV-203", {})


def test_total_that_differs_from_the_lines_is_left_to_the_price_check() -> None:
    """That is a mistake of the carrier and not of the reading, so it becomes a dispute."""
    rows: list[list[str]] = [
        [name, "460.00" if name == "Total charged" else old] for name, old in DETAILS
    ]
    assert read_invoice(with_details(rows), "INV-203", AGREED).total_charged == Decimal("460.00")


def test_two_prices_for_one_shipment_are_refused(tmp_path: Path) -> None:
    """Choosing one of them would be a guess."""
    path: Path = tmp_path / "agreed.json"
    record: str = '{"shipment_number": "S", "agreed_price": "1.00", "account": "A"}'
    path.write_text(f"[{record}, {record}]")
    with pytest.raises(ValueError, match="more than one agreed price"):
        load_agreed_prices(path)
