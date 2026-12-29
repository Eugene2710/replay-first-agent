"""Run the whole workflow with the real browser and the real GnuCash, without a paid model.

Run inside the container: docker compose exec desktop pytest tests/test_workflow_screen.py
"""

from contextlib import AbstractContextManager
from decimal import Decimal
from pathlib import Path

import pytest

from replay_agent.browser import CarrierBrowser, open_browser
from replay_agent.carrier_rules import STORE_NAME
from replay_agent.carrier_site import SiteText, render_page, serve_site
from replay_agent.enter_bill import BOOK_PATH, open_fresh_book
from replay_agent.gnucash_steps import store_name
from replay_agent.invoice import Invoice, load_agreed_prices, load_invoices
from replay_agent.planner import Planner, ToolCall, ToolResult, Turn, Usage
from replay_agent.run_log import RunRecord
from replay_agent.step_store import load_steps, save_steps
from replay_agent.steps import Step
from replay_agent.verifier import count_records, find_bill_problems
from replay_agent.workflow import ModelHelp, run_workflow

pytestmark = pytest.mark.desktop

INVOICES: dict[str, Invoice] = {
    invoice.invoice_number: invoice for invoice in load_invoices(Path("samples/invoices.json"))
}
UNCHANGED: SiteText = SiteText()
NO_MODEL: ModelHelp = ModelHelp()


def read_steps(name: str) -> list[Step]:
    """Return steps that a verified run of Claude Haiku 5.5 on INV-203 has saved."""
    lines: list[str] = Path("tests/data", name).read_text().splitlines()
    return [Step.model_validate_json(line) for line in lines]


BILL_STEPS: list[Step] = read_steps("steps-from-inv-203.jsonl")
WEBSITE_STEPS: list[Step] = read_steps("website-steps-from-inv-203.jsonl")


@pytest.fixture
def store_path(tmp_path: Path) -> Path:
    """Return a store with the steps for both applications."""
    path: Path = tmp_path / "steps.db"
    save_steps(path, store_name(INVOICES["INV-203"]), BILL_STEPS)
    save_steps(path, STORE_NAME, WEBSITE_STEPS)
    return path


def run(
    invoice_number: str,
    store_path: Path,
    text: SiteText = UNCHANGED,
    model_help: ModelHelp = NO_MODEL,
) -> RunRecord:
    """Run the workflow on a website with these names."""

    def answer(address: str) -> tuple[int, str]:
        return render_page(address, list(INVOICES.values()), text)

    with serve_site(answer) as site_url:

        def open_site() -> AbstractContextManager[CarrierBrowser]:
            return open_browser(site_url, invoice_number)

        record, _ = run_workflow(
            invoice_number,
            open_site,
            load_agreed_prices(Path("samples/agreed_prices.json")),
            open_fresh_book,
            BOOK_PATH,
            store_path,
            model_help,
        )
    return record


def check_saved_bill(record: RunRecord, invoice_number: str) -> None:
    """Compare the file with the sample invoice, and not with what was read from the website."""
    assert record.success, record.stop_reason
    assert record.outcome == "entered"
    assert record.wrong_entries == 0
    assert find_bill_problems(BOOK_PATH, INVOICES[invoice_number]) == []
    assert count_records(BOOK_PATH)["bill"] == 1


@pytest.mark.parametrize("invoice_number", ["INV-203", "INV-205"])
def test_website_to_saved_bill_without_a_model(invoice_number: str, store_path: Path) -> None:
    """The finish check of this step."""
    record: RunRecord = run(invoice_number, store_path)
    check_saved_bill(record, invoice_number)
    assert record.model_calls == 0


def test_disputed_invoice_is_only_logged(store_path: Path) -> None:
    """INV-204 is read from the real page, and the book stays exactly as it was."""
    open_fresh_book()
    before: bytes = BOOK_PATH.read_bytes()
    record: RunRecord = run("INV-204", store_path)
    assert record.outcome == "disputed"
    assert "charged 482.50, but the agreed price is 450.00" in record.stop_reason
    assert record.model_calls == 0
    assert BOOK_PATH.read_bytes() == before


class PreparedModel:
    """Returns one prepared action per turn."""

    model = "prepared"
    rate_limit_seconds = 0.0

    def __init__(self, *calls: ToolCall) -> None:
        """Remember the actions."""
        self.calls = list(calls)
        self.results: list[ToolResult] = []

    def start(self, task: str) -> Planner:
        """Start a conversation."""
        return self

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Return the next action."""
        self.results += results
        return Turn([self.calls.pop(0)], Usage(), Decimal("0"), "tool_use")


FINISH: ToolCall = ToolCall("9", "finish", {})


def test_button_renamed_by_the_website_is_repaired_once(store_path: Path) -> None:
    """The page itself is different. The saved steps were not touched before the run."""
    changed: SiteText = SiteText(search_button="Find invoice")
    model: PreparedModel = PreparedModel(
        ToolCall("1", "click", {"control": "Find invoice"}), FINISH
    )
    record: RunRecord = run("INV-205", store_path, changed, ModelHelp(repair_website=model.start))
    check_saved_bill(record, "INV-205")
    assert record.model_calls == 2
    differing: list[tuple[Step, Step]] = [
        (old, new)
        for old, new in zip(WEBSITE_STEPS, load_steps(store_path, STORE_NAME), strict=True)
        if old != new
    ]
    assert [(old.arguments, new.arguments) for old, new in differing] == [
        ({"control": "Search"}, {"control": "Find invoice"})
    ]
    again: RunRecord = run("INV-203", store_path, changed)
    check_saved_bill(again, "INV-203")
    assert again.model_calls == 0


def test_repair_that_goes_to_the_wrong_page_enters_nothing(store_path: Path) -> None:
    """The model presses a wrong control and says that it is done."""
    changed: SiteText = SiteText(search_button="Find invoice")
    model: PreparedModel = PreparedModel(
        ToolCall("1", "click", {"control": "Home"}),
        FINISH,
        ToolCall("2", "give_up", {"reason": "the results do not open"}),
    )
    open_fresh_book()
    before: bytes = BOOK_PATH.read_bytes()
    record: RunRecord = run("INV-205", store_path, changed, ModelHelp(repair_website=model.start))
    assert "the step is not done" in model.results[-1].text
    assert record.outcome == "stopped"
    assert BOOK_PATH.read_bytes() == before
    assert load_steps(store_path, STORE_NAME) == WEBSITE_STEPS
