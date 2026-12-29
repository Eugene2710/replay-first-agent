"""Check replaying with a pretend screen: when it goes on, when it waits and when it stops."""

import shutil
from pathlib import Path

import pytest

from replay_agent.enter_bill import run_replay
from replay_agent.gnucash_steps import store_name
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import ToolCall
from replay_agent.run_log import RunRecord
from replay_agent.step_store import save_steps
from replay_agent.steps import ScreenState, Step
from replay_agent.tools import ToolError

PROJECT_PATH: Path = Path(__file__).parent.parent
INVOICE, DISPUTED_INVOICE = load_invoices(PROJECT_PATH / "samples" / "invoices.json")[:2]


def state(*windows: str) -> ScreenState:
    """Return a screen with these windows and an empty status bar."""
    return ScreenState(windows=list(windows), status_bar="")


ACCOUNTS: ScreenState = state("book - Accounts - GnuCash")
NEW_BILL: ScreenState = state("*book - Accounts - GnuCash", "New Bill")
NUMBERED: ScreenState = state("*book - Accounts - GnuCash", "New Bill - {invoice_number}")
SAVED: ScreenState = state("book - View Bill - {invoice_number} - GnuCash")
# Far fewer steps than a real bill needs. The pretend screen saves a finished book at the end.
STEPS: list[Step] = [
    Step(
        intent="",
        action="choose_menu_item",
        arguments={"item": "New Bill…"},
        expect_before=ACCOUNTS,
        expect_after=NEW_BILL,
    ),
    Step(
        intent="",
        action="fill_box",
        arguments={"window": "New Bill", "label": "Bill ID", "text": "{invoice_number}"},
        expect_before=NEW_BILL,
        expect_after=NUMBERED,
    ),
    Step(
        intent="",
        action="click",
        arguments={"window": "- GnuCash", "button": "Save"},
        expect_before=NUMBERED,
        expect_after=SAVED,
    ),
]


class PretendScreen:
    """Stands in for GnuCash: shows a prepared screen after each action."""

    def __init__(self, book_path: Path) -> None:
        """Prepare the screens that the steps expect."""
        self.book_path = book_path
        self.shown: list[ScreenState] = [
            ACCOUNTS,
            NEW_BILL,
            state("*book - Accounts - GnuCash", "New Bill - INV-203"),
            state("book - View Bill - INV-203 - GnuCash"),
        ]
        self.ran: list[ToolCall] = []
        # How many times the previous screen is still seen after an action.
        self.late_reads = 0
        self.reads_left = 0
        self.unsaved = False
        self.failing_action = ""

    def run(self, call: ToolCall) -> str:
        """Pretend to do the action."""
        if call.name == self.failing_action:
            raise ToolError("expected exactly 1 box, found 0")
        self.ran.append(call)
        self.reads_left = self.late_reads
        if call.input.get("button") == "Save":
            shutil.copyfile(PROJECT_PATH / "tests/data/inv-203-posted.gnucash", self.book_path)
        return "done"

    def read_state(self) -> ScreenState:
        """Return the prepared screen, or the one before it while the new one is late."""
        if self.reads_left > 0:
            self.reads_left -= 1
            return self.shown[len(self.ran) - 1]
        return self.shown[len(self.ran)]

    def open_windows(self) -> list[str]:
        """Return the titles of the open windows."""
        return self.shown[len(self.ran)].windows

    def has_unsaved_changes(self) -> bool:
        """Tell whether there are changes that are not in the file."""
        return self.unsaved

    def total(self) -> str:
        """Return the total shown on the bill."""
        return "$450.00"

    def payable_account(self) -> str:
        """Return the account in the posting window."""
        return "Liabilities:Accounts Payable"

    def posting_date(self) -> str:
        """Return the date in the posting window."""
        return "2026-12-22"

    def is_posted(self, invoice_number: str) -> bool:
        """Tell whether the bill on the screen is posted."""
        return True


@pytest.fixture
def screen(tmp_path: Path) -> PretendScreen:
    """Return a pretend screen on a copy of the empty book."""
    book_path: Path = tmp_path / "book.gnucash"
    shutil.copyfile(PROJECT_PATH / "samples" / "test-books.gnucash", book_path)
    return PretendScreen(book_path)


def replay(
    screen: PretendScreen, steps: list[Step] = STEPS, invoice: Invoice = INVOICE
) -> RunRecord:
    """Save the steps and replay them, without waiting long for a screen that never comes."""
    store_path: Path = screen.book_path.parent / "steps.db"
    if steps:
        save_steps(store_path, store_name(invoice), steps)
    return run_replay(invoice, screen.book_path, store_path, screen, wait_seconds=0.3)


def test_matching_screens_are_replayed_and_verified(screen: PretendScreen) -> None:
    """The invoice's own values are typed, and no model is involved."""
    record: RunRecord = replay(screen)
    assert record.success, record.stop_reason
    assert record.approach == "replay"
    assert record.model_calls == 0
    assert record.cost_dollars == 0
    assert record.seconds > 0
    assert [call.name for call in screen.ran] == ["choose_menu_item", "fill_box", "click"]
    assert screen.ran[1].input["text"] == "INV-203"
    assert len(record.actions) == 3


def test_wrong_screen_before_a_step_stops_before_the_action(screen: PretendScreen) -> None:
    """An action on an unknown screen could go anywhere."""
    screen.shown[0] = state("book - Accounts - GnuCash", "Save file automatically?")
    record: RunRecord = replay(screen)
    assert not record.success
    assert record.stop_reason.startswith("step 1 of 3 (choose_menu_item) was not run")
    assert "Save file automatically?" in record.stop_reason
    assert screen.ran == []


def test_wrong_screen_after_a_step_stops_the_later_steps(screen: PretendScreen) -> None:
    """The action happened, but did not do what it did in the saved run."""
    screen.shown[2] = state("*book - Accounts - GnuCash", "New Bill - INV-20")
    record: RunRecord = replay(screen)
    assert record.stop_reason.startswith("step 2 of 3 (fill_box) did not lead to")
    assert len(screen.ran) == 2
    assert record.actions[-1]["after"]["windows"][1] == "New Bill - INV-20"


def test_different_status_bar_alone_stops_the_run(screen: PretendScreen) -> None:
    """In the grid only the status bar tells which column is active."""
    screen.shown[1] = ScreenState(windows=NEW_BILL.windows, status_bar="Enter the type of Entry")
    record: RunRecord = replay(screen)
    assert "step 1 of 3" in record.stop_reason
    assert "Enter the type of Entry" in record.stop_reason
    assert len(screen.ran) == 1


def test_late_screen_is_waited_for(screen: PretendScreen) -> None:
    """A window opens a moment after the click, which is not a changed screen."""
    screen.late_reads = 1
    record: RunRecord = replay(screen)
    assert record.success, record.stop_reason


def test_missing_control_stops_the_run(screen: PretendScreen) -> None:
    """The step is not tried again, and nothing after it is done."""
    screen.failing_action = "fill_box"
    record: RunRecord = replay(screen)
    assert record.stop_reason == ("step 2 of 3 (fill_box) failed: expected exactly 1 box, found 0")
    assert record.actions[-1]["is_error"]
    assert [call.name for call in screen.ran] == ["choose_menu_item"]
    # Tells the screen that no pause is needed, because the engine waits for the saved screen.
    assert screen.ran[0].is_saved
    assert record.wrong_entries == 0


def test_saved_step_is_still_checked_for_safety(screen: PretendScreen) -> None:
    """A saved step is not trusted more than the model that made it."""
    bad: Step = STEPS[1].model_copy(update={"arguments": STEPS[1].arguments | {"text": "INV-9"}})
    record: RunRecord = replay(screen, [STEPS[0], bad, STEPS[2]])
    assert "blocked: 'INV-9'" in record.stop_reason
    assert len(screen.ran) == 1


def test_unreadable_screen_stops_the_run(screen: PretendScreen) -> None:
    """A screen that cannot be read does not match."""

    class UnreadableScreen(PretendScreen):
        def read_state(self) -> ScreenState:
            raise ToolError("expected exactly 1 steady screen, found 0")

    record: RunRecord = replay(UnreadableScreen(screen.book_path))
    assert "the screen could not be read" in record.stop_reason
    assert not record.success


def test_steps_that_end_too_early_are_not_a_success(screen: PretendScreen) -> None:
    """All steps matched, but the file holds no bill."""
    record: RunRecord = replay(screen, STEPS[:2])
    assert not record.success
    assert "found 0" in record.stop_reason


def test_unsaved_changes_at_the_end_are_not_a_success(screen: PretendScreen) -> None:
    """The file is right, but the screen holds something more."""

    class ChangingScreen(PretendScreen):
        def has_unsaved_changes(self) -> bool:
            return len(self.ran) == 3

    record: RunRecord = replay(ChangingScreen(screen.book_path))
    assert not record.success
    assert "the bill is not saved yet" in record.stop_reason


def test_no_saved_steps_stops_the_run(screen: PretendScreen) -> None:
    """Steps for another number of lines would leave a line out."""
    record: RunRecord = replay(screen, [])
    assert record.stop_reason == "no steps are saved for 'GnuCash bill with 2 lines'"
    assert screen.ran == []


def test_placeholder_without_a_value_stops_before_the_first_action(screen: PretendScreen) -> None:
    """Every step is filled in first, so a bill is never left half entered for this reason."""
    bad: Step = STEPS[1].model_copy(update={"arguments": {"text": "{lines[7].description}"}})
    record: RunRecord = replay(screen, [STEPS[0], bad])
    assert "no value for {lines[7].description}" in record.stop_reason
    assert screen.ran == []


def test_disputed_repeated_and_half_entered_bills_are_refused(screen: PretendScreen) -> None:
    """The same rules as for the other approaches."""
    disputed: RunRecord = replay(screen, invoice=DISPUTED_INVOICE)
    assert disputed.stop_reason.startswith("refused: INV-204 is disputed")

    screen.unsaved = True
    assert "unsaved changes" in replay(screen).stop_reason

    screen.unsaved = False
    shutil.copyfile(PROJECT_PATH / "tests/data/inv-203-posted.gnucash", screen.book_path)
    assert "already in the book" in replay(screen).stop_reason
    assert screen.ran == []


def test_unreadable_screen_or_book_at_the_start_still_leaves_a_record(
    screen: PretendScreen,
) -> None:
    """Every run is logged, also one that ended before its first step."""

    class UnreadableScreen(PretendScreen):
        def has_unsaved_changes(self) -> bool:
            raise ToolError("expected exactly 1 steady screen, found 0")

    record: RunRecord = replay(UnreadableScreen(screen.book_path))
    assert not record.success
    assert record.stop_reason.startswith("stopped before entering: ToolError")
    # Nothing was tried, so this says nothing about how safely the approach stops.
    assert record.wrong_entries is None

    screen.book_path.write_text("damaged")
    record = replay(screen)
    assert not record.success
    assert record.stop_reason.startswith("stopped before entering: ")
    assert screen.ran == []
