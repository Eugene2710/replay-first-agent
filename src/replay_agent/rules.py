"""Decide in ordinary code whether an invoice may be entered."""

from decimal import Decimal

from replay_agent.invoice import Invoice

CENT: Decimal = Decimal("0.01")


def find_dispute_reasons(invoice: Invoice) -> list[str]:
    """Return why the invoice must not be entered. An empty list means it is allowed."""
    reasons: list[str] = []
    if invoice.total_charged <= 0:
        reasons.append(f"the total {invoice.total_charged} is not more than zero")
    if invoice.total_charged != invoice.agreed_price:
        reasons.append(
            f"charged {invoice.total_charged}, but the agreed price is {invoice.agreed_price}"
        )
    # GnuCash rounds each line to the cent, so the saved total could differ from the invoice.
    for line in invoice.lines:
        line_amount: Decimal = line.quantity * line.unit_price
        if line_amount % CENT != 0:
            reasons.append(f"the line {line.description} has part of a cent: {line_amount}")
    # GnuCash works out its own total from the lines, so a matching total is not enough:
    # lines that add up to something else would be saved as a different amount.
    lines_total: Decimal = sum(
        (line.quantity * line.unit_price for line in invoice.lines), Decimal("0")
    )
    if lines_total != invoice.total_charged:
        reasons.append(f"the lines add up to {lines_total}, not {invoice.total_charged}")
    return reasons
