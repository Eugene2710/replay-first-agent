"""Check that the made-up invoices are consistent, so later tests can rely on them."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

SAMPLES_PATH: Path = Path(__file__).parent.parent / "samples" / "invoices.json"


def load_invoices() -> list[dict[str, Any]]:
    """Return every sample invoice."""
    invoices: list[dict[str, Any]] = json.loads(SAMPLES_PATH.read_text())
    return invoices


def test_lines_add_up_to_the_total() -> None:
    """Each invoice's lines add up to its total, to the cent."""
    for invoice in load_invoices():
        total: Decimal = Decimal("0")
        for line in invoice["lines"]:
            total += Decimal(line["quantity"]) * Decimal(line["unit_price"])
        assert total == Decimal(invoice["total_charged"])


def test_expected_outcome_follows_the_agreed_price() -> None:
    """Only an invoice charged at exactly the agreed price should be entered."""
    for invoice in load_invoices():
        prices_match: bool = Decimal(invoice["total_charged"]) == Decimal(invoice["agreed_price"])
        assert invoice["expected_outcome"] == ("enter" if prices_match else "dispute")
