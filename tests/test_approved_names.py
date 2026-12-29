"""Check what a new name for a box allows once a person has approved it, and what it does not."""

from pathlib import Path

import pytest
from test_agent import PretendScreen

from replay_agent.gnucash_bill import GnuCashBill
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import ToolCall
from replay_agent.steps import ScreenState, Step
from replay_agent.tools import ToolError

INVOICE: Invoice = load_invoices(Path(__file__).parent.parent / "samples" / "invoices.json")[0]
SCREEN: PretendScreen = PretendScreen(Path("unused"))
APPROVED: GnuCashBill = GnuCashBill(INVOICE, SCREEN, {"Reference": "Billing ID"})
NOT_APPROVED: GnuCashBill = GnuCashBill(INVOICE, SCREEN)
STATE: ScreenState = ScreenState(windows=["New Bill"], status_bar="")


def fill(label: str, text: str) -> ToolCall:
    """Return the action that fills a box in the New Bill window."""
    return ToolCall("1", "fill_box", {"window": "New Bill", "label": label, "text": text})


def saved(label: str, text: str) -> Step:
    """Return a saved step that fills a box."""
    return Step(
        intent="Enter the shipment number",
        action="fill_box",
        arguments=fill(label, text).input,
        expect_before=STATE,
        expect_after=STATE,
    )


def test_approved_name_may_be_filled_and_repaired() -> None:
    """The new name counts as the old one, for the model and for later replays."""
    call: ToolCall = fill("Reference", "SHP-1001")
    APPROVED.check_action(call)
    for step in (saved("Billing ID", "SHP-1001"), saved("Reference", "SHP-1001")):
        APPROVED.check_repair_action(call, step)
        assert APPROVED.is_action_for_step(call, step)
    # The new name is what the next replay has to look for.
    assert APPROVED.control_to_save(call) == {"window": "New Bill", "label": "Reference"}


def test_name_that_nobody_approved_stays_blocked() -> None:
    """The program cannot know what a box with an unknown name is for."""
    with pytest.raises(ToolError, match="'Reference' may not be filled in"):
        NOT_APPROVED.check_action(fill("Reference", "SHP-1001"))


@pytest.mark.parametrize("text", ["INV-203", "SHP-9999", "450.00"])
def test_approved_box_accepts_only_its_own_value(text: str) -> None:
    """Approving a name does not loosen what may be typed there."""
    with pytest.raises(ToolError, match="is not what the invoice has for"):
        APPROVED.check_action(fill("Reference", text))


def test_approved_name_cannot_be_used_to_repair_another_step() -> None:
    """Otherwise the bill number could be left out while the shipment is filled twice."""
    with pytest.raises(ToolError, match="only this step"):
        APPROVED.check_repair_action(fill("Reference", "SHP-1001"), saved("Bill ID", "INV-203"))


def test_label_that_is_not_text_is_blocked_and_does_not_crash() -> None:
    """A model can send anything."""
    call: ToolCall = ToolCall(
        "1", "fill_box", {"window": "New Bill", "label": ["Reference"], "text": "SHP-1001"}
    )
    with pytest.raises(ToolError):
        APPROVED.check_action(call)
