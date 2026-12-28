"""Check which invoices may be entered, and that invoice data is read safely."""

from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from replay_agent.invoice import Invoice, InvoiceLine, load_invoices
from replay_agent.rules import find_dispute_reasons

INVOICES_PATH: Path = Path(__file__).parent.parent / "samples" / "invoices.json"


def get_invoice(invoice_number: str) -> Invoice:
    """Return one sample invoice by its number."""
    return {invoice.invoice_number: invoice for invoice in load_invoices(INVOICES_PATH)}[
        invoice_number
    ]


def test_matching_price_is_allowed() -> None:
    """INV-203 is charged at the agreed price, so nothing stops it."""
    assert find_dispute_reasons(get_invoice("INV-203")) == []


def test_higher_price_is_blocked() -> None:
    """INV-204 is charged above the agreed price."""
    assert find_dispute_reasons(get_invoice("INV-204")) == [
        "charged 482.50, but the agreed price is 450.00"
    ]


@pytest.mark.parametrize("agreed_price", ["449.99", "450.01"])
def test_one_cent_is_enough_to_block(agreed_price: str) -> None:
    """A difference of one cent blocks the invoice, whichever side it is on."""
    invoice: Invoice = get_invoice("INV-203").model_copy(
        update={"agreed_price": Decimal(agreed_price)}
    )
    assert len(find_dispute_reasons(invoice)) == 1


def test_lines_that_do_not_add_up_are_blocked() -> None:
    """The total equals the agreed price, but one line is missing."""
    invoice: Invoice = get_invoice("INV-203")
    invoice = invoice.model_copy(update={"lines": invoice.lines[:1]})
    assert find_dispute_reasons(invoice) == ["the lines add up to 380.00, not 450.00"]


def test_line_with_part_of_a_cent_is_blocked() -> None:
    """GnuCash rounds each line, so these two lines would be posted as 200.02."""
    invoice: Invoice = get_invoice("INV-203")
    line: InvoiceLine = invoice.lines[0].model_copy(update={"unit_price": Decimal("100.005")})
    price: Decimal = Decimal("200.01")
    invoice = invoice.model_copy(
        update={"lines": (line, line), "total_charged": price, "agreed_price": price}
    )
    reasons: list[str] = find_dispute_reasons(invoice)
    assert len(reasons) == 2
    assert all("part of a cent" in reason for reason in reasons)


@pytest.mark.parametrize("amount", ["0", "-450.00"])
def test_amount_that_is_not_positive_is_blocked(amount: str) -> None:
    """A bill for nothing, or a refund, is not something this workflow may enter."""
    invoice: Invoice = get_invoice("INV-203")
    line: InvoiceLine = invoice.lines[0].model_copy(update={"unit_price": Decimal(amount)})
    invoice = invoice.model_copy(
        update={
            "lines": (line,),
            "total_charged": Decimal(amount),
            "agreed_price": Decimal(amount),
        }
    )
    assert find_dispute_reasons(invoice) == [f"the total {amount} is not more than zero"]


def test_money_written_as_a_number_is_rejected() -> None:
    """A JSON number would pass through float, which cannot hold every cent exactly."""
    text: str = get_invoice("INV-203").model_dump_json()
    assert '"agreed_price":"450.00"' in text
    with pytest.raises(ValidationError, match="agreed_price"):
        Invoice.model_validate_json(text.replace('"agreed_price":"450.00"', '"agreed_price":450.0'))


@pytest.mark.parametrize("empty_value", ["", " "])
def test_empty_field_is_rejected(empty_value: str) -> None:
    """An empty value could otherwise match a box that was never filled in."""
    text: str = get_invoice("INV-203").model_dump_json()
    with pytest.raises(ValidationError, match="shipment_number"):
        Invoice.model_validate_json(text.replace("SHP-1001", empty_value))
