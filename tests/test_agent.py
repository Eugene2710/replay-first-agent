"""Check the agent loop with a pretend model and a pretend screen, so that it costs nothing."""

import shutil
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path

import pytest

from replay_agent.agent import Limits, keep_steps
from replay_agent.enter_bill import run_agent
from replay_agent.gnucash_bill import GnuCashBill
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import ToolCall, ToolResult, Turn, Usage
from replay_agent.run_log import RunRecord, append_record
from replay_agent.steps import ScreenState
from replay_agent.tools import ToolError

PROJECT_PATH: Path = Path(__file__).parent.parent
ALLOWED_INVOICE, DISPUTED_INVOICE = load_invoices(PROJECT_PATH / "samples" / "invoices.json")[:2]
LIMITS: Limits = Limits(model_calls=5, cost_dollars=Decimal("0.10"))
FILL_NUMBER: ToolCall = ToolCall(
    "1", "fill_box", {"window": "New Bill", "label": "Bill ID", "text": "INV-203"}
)
SAVE: ToolCall = ToolCall("2", "click", {"window": "- GnuCash", "button": "Save"})
FINISH: ToolCall = ToolCall("3", "finish", {})


class ScriptedPlanner:
    """Stands in for the model: returns prepared turns and remembers what it was told."""

    model = "pretend"
    rate_limit_seconds = 0.0

    def __init__(self, *turns: list[ToolCall], cost: str = "0.01") -> None:
        """Prepare one list of actions for each turn. The last one repeats for ever."""
        self.turns = list(turns)
        self.cost = Decimal(cost)
        self.received: list[list[ToolResult]] = []

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Return the next prepared turn."""
        self.received.append(results)
        calls = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        return Turn(calls, Usage(input_tokens=100, output_tokens=10), self.cost, "tool_use")


class PretendScreen:
    """Stands in for GnuCash: pressing Save puts a finished book in place."""

    def __init__(
        self, book_path: Path, saved_book: str = "tests/data/inv-203-posted.gnucash"
    ) -> None:
        """Remember which book pressing Save should produce."""
        self.book_path = book_path
        self.saved_book = PROJECT_PATH / saved_book
        self.ran: list[str] = []
        self.unsaved = False

    def run(self, call: ToolCall) -> str:
        """Pretend to do the action."""
        self.ran.append(call.name)
        if call.input.get("label") == "Billing ID":
            raise ToolError("expected exactly 1 box, found 0")
        if call.input.get("button") == "Save":
            shutil.copyfile(self.saved_book, self.book_path)
        return "done"

    def read_state(self) -> ScreenState:
        """Return a screen whose status bar tells how many actions ran before."""
        return ScreenState(windows=self.open_windows(), status_bar=str(len(self.ran)))

    def open_windows(self) -> list[str]:
        """Return the titles of the open windows."""
        return ["test-books.gnucash - Edit Bill - INV-203 - GnuCash"]

    def has_unsaved_changes(self) -> bool:
        """Tell whether the title starts with a star."""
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


# Only for making steps, which never looks at the screen.
ALLOWED_BILL: GnuCashBill = GnuCashBill(ALLOWED_INVOICE, PretendScreen(Path("unused")))


@pytest.fixture
def book_path(tmp_path: Path) -> Path:
    """Return a copy of the empty book."""
    path: Path = tmp_path / "book.gnucash"
    shutil.copyfile(PROJECT_PATH / "samples" / "test-books.gnucash", path)
    return path


@pytest.fixture
def run(book_path: Path) -> Callable[..., RunRecord]:
    """Return a function that runs the agent on the allowed invoice."""

    def run_with(planner: ScriptedPlanner, screen: PretendScreen | None = None) -> RunRecord:
        return run_agent(
            ALLOWED_INVOICE, book_path, planner, screen or PretendScreen(book_path), LIMITS
        )

    return run_with


def test_finished_run_is_verified_and_measured(run: Callable[..., RunRecord]) -> None:
    """The record holds everything the experiment compares."""
    record: RunRecord = run(ScriptedPlanner([FILL_NUMBER], [SAVE], [FINISH]))
    assert record.success
    assert record.approach == "agent only"
    assert record.model_calls == 3
    assert record.input_tokens == 300
    assert record.output_tokens == 30
    assert record.cost_dollars == Decimal("0.03")
    assert record.wrong_entries == 0
    assert record.seconds > 0


def test_model_saying_it_is_finished_is_not_enough(
    run: Callable[..., RunRecord], book_path: Path
) -> None:
    """Nothing was saved, so the verifier decides that the run failed."""
    record: RunRecord = run(ScriptedPlanner([FINISH]))
    assert not record.success
    assert "found 0" in record.stop_reason


def test_wrong_saved_bill_is_counted(book_path: Path, run: Callable[..., RunRecord]) -> None:
    """A saved bill that does not match the invoice is a wrong entry."""
    other_invoice: Invoice = ALLOWED_INVOICE.model_copy(update={"shipment_number": "SHP-9"})
    record: RunRecord = run_agent(
        other_invoice,
        book_path,
        ScriptedPlanner([SAVE], [FINISH]),
        PretendScreen(book_path),
        LIMITS,
    )
    assert not record.success
    assert record.wrong_entries == 1


def test_unexpected_error_still_leaves_a_record(
    run: Callable[..., RunRecord], book_path: Path
) -> None:
    """The model calls made before the error were paid for, so they must not be lost."""

    class BrokenScreen(PretendScreen):
        def run(self, call: ToolCall) -> str:
            super().run(call)
            raise RuntimeError("screen lost")

    record: RunRecord = run(ScriptedPlanner([SAVE], [FINISH]), BrokenScreen(book_path))
    assert not record.success
    assert record.model_calls == 1
    assert record.stop_reason == "stopped by an error: RuntimeError: screen lost"


def test_unreadable_book_still_leaves_a_record(
    run: Callable[..., RunRecord], book_path: Path
) -> None:
    """A book that cannot be checked must not count as a success, or hide the run."""

    class DamagingScreen(PretendScreen):
        def run(self, call: ToolCall) -> str:
            self.book_path.write_text("damaged")
            return "done"

    record: RunRecord = run(ScriptedPlanner([SAVE], [FINISH]), DamagingScreen(book_path))
    assert not record.success
    assert record.model_calls == 2
    assert "the book could not be checked" in record.stop_reason
    # Not zero: nobody knows whether something wrong was saved.
    assert record.wrong_entries is None


def test_disputed_invoice_never_reaches_the_model(book_path: Path) -> None:
    """INV-204 is refused by ordinary code, so it costs nothing."""
    planner: ScriptedPlanner = ScriptedPlanner([FINISH])
    record: RunRecord = run_agent(
        DISPUTED_INVOICE, book_path, planner, PretendScreen(book_path), LIMITS
    )
    assert record.stop_reason.startswith("refused: INV-204 is disputed")
    assert not record.success
    assert record.model_calls == 0
    assert record.cost_dollars == Decimal("0")
    assert planner.received == []


def test_unsaved_changes_stop_the_run_before_the_model(book_path: Path) -> None:
    """A half-entered bill from an earlier run must be looked at by a person."""
    planner: ScriptedPlanner = ScriptedPlanner([FINISH])
    screen: PretendScreen = PretendScreen(book_path)
    screen.unsaved = True
    record: RunRecord = run_agent(ALLOWED_INVOICE, book_path, planner, screen, LIMITS)
    assert "unsaved changes" in record.stop_reason
    assert planner.received == []


def test_time_spent_waiting_for_rate_limits_is_recorded(run: Callable[..., RunRecord]) -> None:
    """The experiment shows this time separately, so it must not get lost."""
    planner: ScriptedPlanner = ScriptedPlanner([FINISH])
    planner.rate_limit_seconds = 2.5
    assert run(planner).rate_limit_seconds == 2.5


def test_step_limit_stops_a_model_that_never_finishes(run: Callable[..., RunRecord]) -> None:
    """Without this limit the loop would run for ever."""
    record: RunRecord = run(ScriptedPlanner([FILL_NUMBER]))
    assert not record.success
    assert record.model_calls == 5
    assert record.stop_reason == "limit of 5 model calls reached"


def test_cost_limit_stops_the_run(run: Callable[..., RunRecord]) -> None:
    """The third call is not made, because the first two already cost more than the limit."""
    record: RunRecord = run(ScriptedPlanner([FILL_NUMBER], cost="0.06"))
    assert record.model_calls == 2
    assert record.stop_reason == "limit of $0.10 reached"


def test_failed_action_is_reported_and_later_ones_are_skipped(
    run: Callable[..., RunRecord], book_path: Path
) -> None:
    """The model planned the later actions for a screen that it did not get."""
    missing: ToolCall = ToolCall(
        "9", "fill_box", {"window": "New Bill", "label": "Billing ID", "text": "SHP-1001"}
    )
    planner: ScriptedPlanner = ScriptedPlanner([missing, SAVE], [FINISH])
    screen: PretendScreen = PretendScreen(book_path)
    run(planner, screen)
    first, second = planner.received[1]
    assert first.is_error and "found 0" in first.text
    assert second.is_error and "not run" in second.text
    # Every action needs an answer, or the API refuses the next request.
    assert [first.call_id, second.call_id] == ["9", "2"]
    assert screen.ran == ["fill_box"]


def test_blocked_action_never_reaches_the_screen(
    run: Callable[..., RunRecord], book_path: Path
) -> None:
    """The model hears why, and may try something else."""
    bad_call: ToolCall = ToolCall(
        "1", "fill_box", {"window": "New Bill", "label": "Bill ID", "text": "INV-999"}
    )
    planner: ScriptedPlanner = ScriptedPlanner([bad_call], [FINISH])
    screen: PretendScreen = PretendScreen(book_path)
    run(planner, screen)
    assert planner.received[1][0].is_error
    assert "blocked" in planner.received[1][0].text
    assert screen.ran == []


def test_giving_up_stops_with_the_reason(run: Callable[..., RunRecord]) -> None:
    """Stopping when unsure is allowed, and the reason is kept."""
    record: RunRecord = run(ScriptedPlanner([ToolCall("1", "give_up", {"reason": "no vendor"})]))
    assert not record.success
    assert record.stop_reason == "the model gave up: no vendor"


def test_turn_without_an_action_stops_the_run(run: Callable[..., RunRecord]) -> None:
    """Text alone changes nothing on the screen, so waiting for more would be a guess."""
    record: RunRecord = run(ScriptedPlanner([]))
    assert record.model_calls == 1
    assert record.stop_reason == "the model stopped without an action (tool_use)"


def test_record_holds_the_screen_before_and_after_each_action(
    run: Callable[..., RunRecord],
) -> None:
    """Replaying needs to know what the screen should show at both moments."""
    record: RunRecord = run(ScriptedPlanner([FILL_NUMBER, SAVE], [FINISH]))
    seen: list[tuple[str, str]] = [
        (action["before"]["status_bar"], action["after"]["status_bar"]) for action in record.actions
    ]
    assert seen == [("0", "1"), ("1", "2"), ("2", "2")]


def test_unreadable_screen_does_not_fail_an_action_that_worked(
    run: Callable[..., RunRecord], book_path: Path
) -> None:
    """Told that it failed, the model would do the action a second time."""

    class UnreadableScreen(PretendScreen):
        def read_state(self) -> ScreenState:
            raise ToolError("expected exactly 1 steady screen, found 0")

    record: RunRecord = run(ScriptedPlanner([SAVE], [FINISH]), UnreadableScreen(book_path))
    assert record.success
    assert record.actions[0]["after"] is None


def test_failed_unverified_and_refused_runs_save_nothing(
    run: Callable[..., RunRecord], book_path: Path, tmp_path: Path
) -> None:
    """Steps from a run that was not verified could repeat its mistake for ever."""
    store_path: Path = tmp_path / "steps.db"
    failed: RunRecord = run(ScriptedPlanner([ToolCall("1", "give_up", {"reason": "no vendor"})]))
    unverified: RunRecord = run(ScriptedPlanner([FILL_NUMBER], [FINISH]))
    refused: RunRecord = run_agent(
        DISPUTED_INVOICE, book_path, ScriptedPlanner([FINISH]), PretendScreen(book_path), LIMITS
    )
    for record in (failed, unverified, refused):
        message: str = keep_steps(ALLOWED_BILL, record, store_path)
        assert message == "no steps saved: the run was not verified"
        assert not store_path.exists()


def test_verified_run_with_an_unknown_screen_saves_nothing(
    run: Callable[..., RunRecord], tmp_path: Path
) -> None:
    """The bill is right, but the run did not fill in every field, so it cannot be repeated."""
    record: RunRecord = run(ScriptedPlanner([SAVE], [FINISH]))
    assert record.success
    assert keep_steps(ALLOWED_BILL, record, tmp_path / "steps.db").startswith("no steps saved")
    assert not (tmp_path / "steps.db").exists()


def test_every_run_is_added_to_the_log(tmp_path: Path) -> None:
    """Earlier runs stay in the log, and a cost comes back exactly as it was."""
    log_path: Path = tmp_path / "runs" / "runs.jsonl"
    record: RunRecord = RunRecord(
        approach="agent only",
        invoice_number="INV-203",
        model="pretend",
        started_at="2026-12-28T00:00:00+00:00",
        cost_dollars=Decimal("0.00412345"),
    )
    append_record(log_path, record)
    append_record(log_path, record)
    lines: list[str] = log_path.read_text().splitlines()
    assert [RunRecord.model_validate_json(line) for line in lines] == [record, record]


def test_bill_saved_by_a_run_that_did_not_finish_is_noted(run: Callable[..., RunRecord]) -> None:
    """The bill is in the book and right, so the run is neither a success nor a safe stop."""
    record: RunRecord = run(ScriptedPlanner([SAVE]))
    assert record.stop_reason == "limit of 5 model calls reached"
    assert not record.success
    assert record.wrong_entries == 0
    assert record.is_result_saved
