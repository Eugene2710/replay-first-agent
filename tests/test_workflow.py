"""Check the whole workflow with a pretend browser, GnuCash and model: what is logged and saved."""

import shutil
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from decimal import Decimal
from pathlib import Path

import pytest

from replay_agent.carrier_rules import STORE_NAME
from replay_agent.gnucash_steps import store_name
from replay_agent.invoice import AgreedPrice, Invoice, load_agreed_prices, load_invoices
from replay_agent.invoice_page import PageText
from replay_agent.planner import Planner, StartPlanner, ToolCall, ToolResult, Turn, Usage
from replay_agent.run_log import RunRecord
from replay_agent.step_store import load_steps, save_steps
from replay_agent.steps import ScreenState, Step
from replay_agent.tools import ToolError
from replay_agent.workflow import ModelHelp, run_workflow

PROJECT_PATH: Path = Path(__file__).parent.parent
INVOICE, DISPUTED_INVOICE = load_invoices(PROJECT_PATH / "samples" / "invoices.json")[:2]
AGREED: dict[str, AgreedPrice] = load_agreed_prices(PROJECT_PATH / "samples/agreed_prices.json")
SITE_NAME: str = "Example Harbour Freight"
NO_MODEL: ModelHelp = ModelHelp()


def state(*windows: str) -> ScreenState:
    """Return a screen with these windows and an empty status bar."""
    return ScreenState(windows=list(windows), status_bar="")


START: ScreenState = state(f"Find an invoice - {SITE_NAME}")
RESULTS: ScreenState = state(f"Results for {{invoice_number}} - {SITE_NAME}")
OPENED: ScreenState = state(f"Invoice {{invoice_number}} - {SITE_NAME}")


def step(action: str, arguments: dict[str, str], before: ScreenState, after: ScreenState) -> Step:
    """Return a saved step."""
    return Step(
        intent="Do it",
        action=action,
        arguments=arguments,
        expect_before=before,
        expect_after=after,
    )


WEBSITE_STEPS: list[Step] = [
    step("fill_box", {"label": "Invoice number", "text": "{invoice_number}"}, START, START),
    step("click", {"control": "Search"}, START, RESULTS),
    step("click", {"control": "{invoice_number}"}, RESULTS, OPENED),
]
ACCOUNTS: ScreenState = state("book - Accounts - GnuCash")
SAVED: ScreenState = state("book - View Bill - {invoice_number} - GnuCash")
# Far fewer than a real bill needs. The pretend GnuCash saves a finished book.
BILL_STEPS: list[Step] = [step("click", {"window": "- GnuCash", "button": "Save"}, ACCOUNTS, SAVED)]


class PretendBrowser:
    """Goes from page to page when the right control is used."""

    def __init__(self, invoice: Invoice, search_button: str = "Search") -> None:
        """Open the start page."""
        self.invoice = invoice
        self.search_button = search_button
        self.title = f"Find an invoice - {SITE_NAME}"
        self.total = str(invoice.total_charged)

    def run(self, call: ToolCall) -> str:
        """Do the action, or fail as a missing control does."""
        number: str = self.invoice.invoice_number
        pages: dict[str, str] = {self.search_button: f"Results for {number}"}
        if self.title.startswith("Results"):
            pages = {number: f"Invoice {number}"}
        if call.name == "click":
            if call.input["control"] not in pages:
                raise ToolError("expected exactly 1 button or link, found 0")
            self.title = f"{pages[call.input['control']]} - {SITE_NAME}"
        return "done"

    def read_state(self) -> ScreenState:
        """Return the title."""
        return state(self.title)

    def read_page(self) -> PageText:
        """Return the invoice page."""
        invoice: Invoice = self.invoice
        lines: list[list[str]] = [
            [
                line.description,
                str(line.quantity),
                str(line.unit_price),
                str(line.quantity * line.unit_price),
            ]
            for line in invoice.lines
        ]
        details: list[list[str]] = [
            ["Invoice number", invoice.invoice_number],
            ["Carrier", invoice.vendor],
            ["Shipment number", invoice.shipment_number],
            ["Invoice date", invoice.invoice_date.isoformat()],
            ["Currency", invoice.currency],
            ["Total charged", self.total],
        ]
        header: list[str] = ["Description", "Quantity", "Unit price", "Amount"]
        return PageText(self.title, [("Invoice details", details), ("Charges", [header, *lines])])


class PretendGnuCash:
    """Pressing Save puts a finished book in place."""

    def __init__(self, book_path: Path, saved_book: str) -> None:
        """Start with the list of accounts."""
        self.book_path = book_path
        self.saved_book = PROJECT_PATH / saved_book
        self.is_saved = False

    def run(self, call: ToolCall) -> str:
        """Save the book."""
        shutil.copyfile(self.saved_book, self.book_path)
        self.is_saved = True
        return "done"

    def read_state(self) -> ScreenState:
        """Return the accounts before saving, and the bill after it."""
        return state(*self.open_windows())

    def open_windows(self) -> list[str]:
        """Return the titles of the open windows."""
        saved: str = "book - View Bill - INV-203 - GnuCash"
        return [saved] if self.is_saved else ACCOUNTS.windows

    def has_unsaved_changes(self) -> bool:
        """Tell whether there are changes that are not in the file."""
        return False

    def is_posted(self, invoice_number: str) -> bool:
        """Tell whether the bill on the screen is posted."""
        return True

    def total(self) -> str:
        """Return the total shown on the bill."""
        return "$450.00"

    def payable_account(self) -> str:
        """Return the account in the posting window."""
        return "Liabilities:Accounts Payable"

    def posting_date(self) -> str:
        """Return the date in the posting window."""
        return "2026-12-22"


class PretendModel:
    """Returns one prepared action per turn. The last one repeats for ever."""

    model = "pretend"
    rate_limit_seconds = 0.0

    def __init__(self, *calls: ToolCall) -> None:
        """Prepare the actions."""
        self.calls = list(calls)

    def start(self, task: str) -> Planner:
        """Start a conversation."""
        return self

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Return the next action."""
        call: ToolCall = self.calls.pop(0) if len(self.calls) > 1 else self.calls[0]
        return Turn([call], Usage(), Decimal("0.001"), "tool_use")


FILL_NUMBER: ToolCall = ToolCall("1", "fill_box", {"label": "Invoice number", "text": "INV-203"})
OPEN_INVOICE: ToolCall = ToolCall("2", "click", {"control": "INV-203"})
FINISH: ToolCall = ToolCall("3", "finish", {})


def click(name: str) -> ToolCall:
    """Return a click on a button or link."""
    return ToolCall("4", "click", {"control": name})


class Run:
    """Everything that one run of the workflow needs, on a copy of the empty book."""

    def __init__(self, folder: Path) -> None:
        """Save the steps for GnuCash and for the website."""
        self.book_path = folder / "book.gnucash"
        shutil.copyfile(PROJECT_PATH / "samples" / "test-books.gnucash", self.book_path)
        self.store_path = folder / "steps.db"
        self.saved_book = "tests/data/inv-203-posted.gnucash"
        self.opened_gnucash = False
        self.messages: list[str] = []
        save_steps(self.store_path, store_name(INVOICE), BILL_STEPS)
        save_steps(self.store_path, STORE_NAME, WEBSITE_STEPS)

    def open_gnucash(self) -> PretendGnuCash:
        """Remember that GnuCash was opened."""
        self.opened_gnucash = True
        return PretendGnuCash(self.book_path, self.saved_book)

    def start(self, browser: PretendBrowser, model_help: ModelHelp = NO_MODEL) -> RunRecord:
        """Run the workflow for the browser's invoice."""

        @contextmanager
        def open_browser() -> Iterator[PretendBrowser]:
            yield browser

        return self.start_with(open_browser(), browser.invoice.invoice_number, model_help)

    def start_with(
        self,
        browser: AbstractContextManager[PretendBrowser],
        invoice_number: str,
        model_help: ModelHelp,
    ) -> RunRecord:
        """Run the workflow with a browser that may not open."""

        def open_browser() -> AbstractContextManager[PretendBrowser]:
            return browser

        record, self.messages = run_workflow(
            invoice_number,
            open_browser,
            AGREED,
            self.open_gnucash,
            self.book_path,
            self.store_path,
            model_help,
            wait_seconds=0.2,
        )
        return record


@pytest.fixture
def run(tmp_path: Path) -> Run:
    """Return a run in a temporary folder, and never in the real runs folder."""
    return Run(tmp_path)


def helper(*calls: ToolCall) -> StartPlanner:
    """Return the function that starts a pretend conversation."""
    return PretendModel(*calls).start


def test_website_to_saved_bill_without_a_model(run: Run) -> None:
    """One record for both applications, and nothing to save again."""
    record: RunRecord = run.start(PretendBrowser(INVOICE))
    assert record.success, record.stop_reason
    assert record.outcome == "entered"
    assert record.approach == "replay"
    assert record.model_calls == 0
    assert record.wrong_entries == 0
    assert [action["application"] for action in record.actions] == [
        *[STORE_NAME] * 3,
        store_name(INVOICE),
    ]
    assert run.messages == []


def test_disputed_invoice_is_logged_and_gnucash_is_never_opened(run: Run) -> None:
    """The run log is the only place where a dispute is noted."""
    before: bytes = run.book_path.read_bytes()
    record: RunRecord = run.start(PretendBrowser(DISPUTED_INVOICE))
    assert record.outcome == "disputed"
    assert not record.success
    assert "charged 482.50, but the agreed price is 450.00" in record.stop_reason
    assert not run.opened_gnucash
    assert run.book_path.read_bytes() == before


def test_page_that_cannot_be_read_stops_before_gnucash(run: Run) -> None:
    """A run that guessed an amount could still pass the verifier."""
    browser: PretendBrowser = PretendBrowser(INVOICE)
    browser.total = "450"
    record: RunRecord = run.start(browser)
    assert record.outcome == "stopped"
    assert "Total charged" in record.stop_reason
    assert not run.opened_gnucash


def test_renamed_button_without_a_model_stops(run: Run) -> None:
    """No option means no model call."""
    record: RunRecord = run.start(PretendBrowser(INVOICE, "Find invoice"))
    assert record.stop_reason.startswith("website: step 2 of 3 (click) failed")
    assert record.model_calls == 0
    assert not run.opened_gnucash


def test_renamed_button_is_repaired_once(run: Run) -> None:
    """The next run needs no model, and the steps for GnuCash are untouched."""
    help_once: ModelHelp = ModelHelp(repair_website=helper(click("Find invoice"), FINISH))
    record: RunRecord = run.start(PretendBrowser(INVOICE, "Find invoice"), help_once)
    assert record.success, record.stop_reason
    assert record.approach == "combined"
    assert record.model_calls == 2
    saved: list[Step] = load_steps(run.store_path, STORE_NAME)
    assert [step.arguments for step in saved] == [
        WEBSITE_STEPS[0].arguments,
        {"control": "Find invoice"},
        WEBSITE_STEPS[2].arguments,
    ]
    assert load_steps(run.store_path, store_name(INVOICE)) == BILL_STEPS

    shutil.copyfile(PROJECT_PATH / "samples" / "test-books.gnucash", run.book_path)
    again: RunRecord = run.start(PretendBrowser(INVOICE, "Find invoice"))
    assert again.success, again.stop_reason
    assert again.model_calls == 0


def test_repair_is_not_saved_when_the_bill_is_wrong(run: Run) -> None:
    """The website part went well, but the file does not hold the bill."""
    run.saved_book = "samples/test-books.gnucash"
    help_once: ModelHelp = ModelHelp(repair_website=helper(click("Find invoice"), FINISH))
    record: RunRecord = run.start(PretendBrowser(INVOICE, "Find invoice"), help_once)
    assert not record.success
    assert load_steps(run.store_path, STORE_NAME) == WEBSITE_STEPS


def test_model_learns_the_website_and_the_steps_are_saved(run: Run) -> None:
    """The steps are the same as those written by hand above, apart from their purpose."""
    save_steps(run.store_path, STORE_NAME, [])
    learn: ModelHelp = ModelHelp(
        learn_website=helper(FILL_NUMBER, click("Search"), OPEN_INVOICE, FINISH)
    )
    record: RunRecord = run.start(PretendBrowser(INVOICE), learn)
    assert record.success, record.stop_reason
    assert record.model_calls == 4
    learned: list[Step] = load_steps(run.store_path, STORE_NAME)
    assert [step.arguments for step in learned] == [step.arguments for step in WEBSITE_STEPS]
    assert [step.expect_after for step in learned] == [step.expect_after for step in WEBSITE_STEPS]


def test_nothing_is_learned_from_a_disputed_invoice(run: Run) -> None:
    """No saved bill has shown that the right page was read."""
    save_steps(run.store_path, STORE_NAME, [])
    fill: ToolCall = ToolCall("1", "fill_box", {"label": "Invoice number", "text": "INV-204"})
    learn: ModelHelp = ModelHelp(
        learn_website=helper(fill, click("Search"), click("INV-204"), FINISH)
    )
    record: RunRecord = run.start(PretendBrowser(DISPUTED_INVOICE), learn)
    assert record.outcome == "disputed"
    assert load_steps(run.store_path, STORE_NAME) == []


def test_website_that_is_down_still_leaves_a_record(run: Run) -> None:
    """Every run is logged, also one that never saw a page."""

    @contextmanager
    def broken() -> Iterator[PretendBrowser]:
        raise ToolError("the website does not answer")
        yield

    record: RunRecord = run.start_with(broken(), "INV-203", ModelHelp())
    assert record.stop_reason == "stopped on the website: ToolError: the website does not answer"
    assert record.outcome == "stopped"
    assert not run.opened_gnucash


def test_gnucash_that_does_not_open_still_leaves_a_record(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The time spent on the website is kept as well."""

    def fail() -> PretendGnuCash:
        raise ToolError("no window")

    monkeypatch.setattr(run, "open_gnucash", fail)
    record: RunRecord = run.start(PretendBrowser(INVOICE))
    assert record.stop_reason == "GnuCash could not be opened: ToolError: no window"
    assert record.seconds > 0
