"""The invoice as the carrier sent it: the source that every check compares against."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter


def require_text(value: object) -> object:
    """Refuse a money value that is not text or already exact."""
    # A JSON number is read as a float first, which cannot hold every cent exactly.
    if not isinstance(value, str | Decimal):
        raise ValueError("write amounts as text, such as '450.00'")
    return value


ExactDecimal = Annotated[Decimal, BeforeValidator(require_text)]


class InvoiceLine(BaseModel):
    """One charge on an invoice."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True, str_min_length=1)

    description: str
    account: str
    quantity: ExactDecimal
    unit_price: ExactDecimal


class Invoice(BaseModel):
    """One carrier invoice, with the price that was agreed beforehand."""

    # Empty text is refused because it would match a box that was never filled in.
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True, str_min_length=1)

    invoice_number: str
    vendor: str
    shipment_number: str
    invoice_date: date
    currency: str
    lines: tuple[InvoiceLine, ...] = Field(min_length=1)
    total_charged: ExactDecimal
    agreed_price: ExactDecimal


def load_invoices(invoices_path: Path) -> list[Invoice]:
    """Read every invoice in a JSON file, stopping with an error if any is incomplete."""
    return TypeAdapter(list[Invoice]).validate_json(invoices_path.read_bytes())
