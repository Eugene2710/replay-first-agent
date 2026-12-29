"""Check what may be done on the carrier website, and what is saved from a run there."""

from typing import Any

import pytest

from replay_agent.carrier_rules import CarrierWebsite, is_allowed_request
from replay_agent.invoice_page import PageText
from replay_agent.planner import ToolCall
from replay_agent.run_log import RunRecord
from replay_agent.steps import ScreenState, Step, StepError
from replay_agent.tools import ToolError

SITE: str = "http://127.0.0.1:8000"
START_PAGE: str = "Find an invoice - Example Harbour Freight"
RESULTS_PAGE: str = "Results for INV-203 - Example Harbour Freight"
INVOICE_PAGE: str = "Invoice INV-203 - Example Harbour Freight"


class PretendBrowser:
    """Shows one title and does nothing."""

    def __init__(self, title: str) -> None:
        """Remember the title."""
        self.title = title

    def run(self, call: ToolCall) -> str:
        """Pretend to do the action."""
        return "done"

    def read_state(self) -> ScreenState:
        """Return the title."""
        return ScreenState(windows=[self.title], status_bar="")

    def read_page(self) -> PageText:
        """Return an empty page."""
        return PageText(self.title, [])


def website(title: str = START_PAGE) -> CarrierWebsite:
    """Return the website for INV-203 while this page is open."""
    return CarrierWebsite("INV-203", PretendBrowser(title))


@pytest.mark.parametrize("address", ["/", "/search?number=INV-203", "/invoices/INV-203"])
def test_needed_pages_may_be_opened(address: str) -> None:
    """Everything that reading this invoice needs."""
    assert is_allowed_request("GET", SITE + address, SITE, "INV-203")


@pytest.mark.parametrize(
    ("method", "url"),
    [
        # Sending something could change data, whatever the button is called.
        ("POST", SITE + "/invoices/INV-203"),
        ("DELETE", SITE + "/invoices/INV-203"),
        # Opening a page should change nothing, but a badly made website may do it anyway.
        ("GET", SITE + "/invoices/INV-203/pay"),
        ("GET", SITE + "/invoices/INV-203?pay=yes"),
        ("GET", SITE + "/pay"),
        ("GET", SITE + "/search?number=INV-203&pay=yes"),
        # Another invoice, and another website.
        ("GET", SITE + "/invoices/INV-205"),
        ("GET", SITE + "/search?number=INV-205"),
        ("GET", "http://127.0.0.1:8001/invoices/INV-203"),
        ("GET", "http://127.0.0.1:8000.example.com/invoices/INV-203"),
        ("GET", "http://127.0.0.1:8000@example.com/invoices/INV-203"),
        ("GET", "https://127.0.0.1:8000/invoices/INV-203"),
        ("GET", "file:///etc/hosts"),
    ],
)
def test_every_other_request_is_refused(method: str, url: str) -> None:
    """The effect is limited, because the name of a button may be new."""
    assert not is_allowed_request(method, url, SITE, "INV-203")


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("fill_box", {"label": "Invoice number", "text": "INV-205"}),
        ("fill_box", {"label": "Invoice number"}),
        ("press_key", {"key": "Return"}),
        ("finish", {}),
    ],
)
def test_other_actions_are_blocked(name: str, arguments: dict[str, Any]) -> None:
    """Only the invoice's own number may be typed, and the start page is not the end."""
    with pytest.raises(ToolError):
        website().check_action(ToolCall("1", name, arguments))


def test_finish_needs_the_page_of_this_invoice() -> None:
    """INV-2031 starts with the same characters."""
    finish: ToolCall = ToolCall("1", "finish", {})
    website(INVOICE_PAGE).check_action(finish)
    with pytest.raises(ToolError, match="INV-203"):
        website("Invoice INV-2031 - Example Harbour Freight").check_action(finish)


def action(tool: str, arguments: dict[str, str], before: str, after: str) -> dict[str, Any]:
    """Return an action as the agent loop writes it down."""
    return {
        "application": "carrier website",
        "tool": tool,
        "input": arguments,
        "answer": "",
        "is_error": False,
        "before": {"windows": [before], "status_bar": ""},
        "after": {"windows": [after], "status_bar": ""},
    }


FILL: dict[str, Any] = action(
    "fill_box", {"label": "Invoice number", "text": "INV-203"}, START_PAGE, START_PAGE
)
SEARCH: dict[str, Any] = action("click", {"control": "Search"}, START_PAGE, RESULTS_PAGE)
OPEN: dict[str, Any] = action("click", {"control": "INV-203"}, RESULTS_PAGE, INVOICE_PAGE)


def record_of(*actions: dict[str, Any], success: bool = True) -> RunRecord:
    """Return the record of a run with these actions."""
    return RunRecord(
        approach="combined",
        invoice_number="INV-203",
        model="pretend",
        started_at="",
        success=success,
        actions=list(actions),
    )


def test_steps_hold_no_number_of_the_invoice() -> None:
    """The next invoice needs the same steps with its own number."""
    look: dict[str, Any] = action("look", {}, START_PAGE, START_PAGE)
    steps: list[Step] = website().make_steps(record_of(look, FILL, SEARCH, OPEN))
    assert [step.arguments for step in steps] == [
        {"label": "Invoice number", "text": "{invoice_number}"},
        {"control": "Search"},
        {"control": "{invoice_number}"},
    ]
    assert steps[1].intent == (
        "Open the page 'Results for {invoice_number} - Example Harbour Freight'"
    )
    assert "INV-203" not in "".join(step.model_dump_json() for step in steps)


def test_unverified_run_gives_no_steps() -> None:
    """Only a verified bill proves that the right page was read."""
    with pytest.raises(StepError, match="verified"):
        website().make_steps(record_of(FILL, SEARCH, OPEN, success=False))


def test_number_that_belongs_to_this_invoice_only_gives_no_steps() -> None:
    """A link with an amount in its name does not exist for the next invoice."""
    odd: dict[str, Any] = action(
        "click", {"control": "INV-203, 450.00"}, RESULTS_PAGE, INVOICE_PAGE
    )
    with pytest.raises(StepError, match="450"):
        website().make_steps(record_of(FILL, SEARCH, odd))


def test_unreadable_screen_gives_no_steps() -> None:
    """There would be nothing to compare a replay with."""
    with pytest.raises(StepError, match="could not be read"):
        website().make_steps(record_of(FILL, SEARCH | {"after": None}))


def test_repair_accepts_a_new_name_but_no_other_kind_of_action() -> None:
    """The request rules limit what a button with a new name can do."""
    screen: ScreenState = ScreenState(windows=[START_PAGE], status_bar="")
    step: Step = Step(
        intent="", action="click", arguments={"control": "Search"}, expect_before=screen,
        expect_after=screen,
    )  # fmt: skip
    website().check_repair_action(ToolCall("1", "look", {}), step)
    website().check_repair_action(ToolCall("1", "click", {"control": "Find invoice"}), step)
    with pytest.raises(ToolError, match="only this step"):
        website().check_repair_action(
            ToolCall("1", "fill_box", {"label": "Invoice number", "text": "INV-203"}), step
        )


def test_new_name_is_saved_with_a_placeholder() -> None:
    """The link of the next invoice shows its own number."""
    site: CarrierWebsite = website()
    assert site.control_to_save(ToolCall("1", "click", {"control": "View INV-203"})) == {
        "control": "View {invoice_number}"
    }
    assert site.control_to_save(
        ToolCall("1", "fill_box", {"label": "Reference", "text": "INV-203"})
    ) == {"label": "Reference"}
    # It could not be used for another invoice, so the next run repairs it again.
    assert site.control_to_save(ToolCall("1", "click", {"control": "INV-203, 450.00"})) == {}
