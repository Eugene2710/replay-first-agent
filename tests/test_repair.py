"""Check repairing one step with a pretend model and a pretend screen, so that it costs nothing."""

import shutil
from decimal import Decimal
from pathlib import Path

import anthropic
import httpx2
import pytest

from replay_agent.agent import Limits
from replay_agent.enter_bill import run_replay
from replay_agent.gnucash_steps import placeholder_values, store_name
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import Planner, ToolCall, ToolResult, Turn, Usage, make_start_planner
from replay_agent.repair import keep_repairs
from replay_agent.run_log import RunRecord
from replay_agent.step_store import load_steps, save_steps
from replay_agent.steps import ScreenState, Step, fill_step
from replay_agent.tools import ToolError

PROJECT_PATH: Path = Path(__file__).parent.parent
INVOICE: Invoice = load_invoices(PROJECT_PATH / "samples" / "invoices.json")[0]
STEPS: list[Step] = [
    Step.model_validate_json(line)
    for line in (PROJECT_PATH / "tests/data/steps-from-inv-203.jsonl").read_text().splitlines()
]
LIMITS: Limits = Limits(model_calls=5, cost_dollars=Decimal("0.10"))

LOOK: ToolCall = ToolCall("1", "look", {"window": "New Bill"})
FILL_SHIPMENT: ToolCall = ToolCall(
    "2", "fill_box", {"window": "New Bill", "label": "Billing ID", "text": "SHP-1001"}
)
CONFIRM_BILL: ToolCall = ToolCall("3", "click", {"window": "New Bill", "button": "OK"})
REFUSE_QUESTION: ToolCall = ToolCall(
    "4", "click", {"window": "Question", "button": "No, not this time"}
)
FINISH: ToolCall = ToolCall("5", "finish", {})
GIVE_UP: ToolCall = ToolCall("6", "give_up", {"reason": "it cannot be done"})


def position_of(name: str, value: str) -> int:
    """Return the place of the first saved step with this argument."""
    return next(
        position for position, step in enumerate(STEPS) if step.arguments.get(name) == value
    )


SHIPMENT: int = position_of("label", "Billing ID")
CONFIRM: int = position_of("window", "New Bill") + 4


def steps_with(position: int, **arguments: str) -> list[Step]:
    """Return the saved steps with one changed, as if the screen had another name for it then."""
    step: Step = STEPS[position]
    changed: Step = step.model_copy(update={"arguments": step.arguments | arguments})
    return [*STEPS[:position], changed, *STEPS[position + 1 :]]


RENAMED_BOX: list[Step] = steps_with(SHIPMENT, label="Reference")


class PretendScreen:
    """Stands in for GnuCash: goes on only when the action is the one the real bill needed."""

    def __init__(self, book_path: Path) -> None:
        """Start before the first step."""
        self.book_path = book_path
        self.saved_book = PROJECT_PATH / "tests/data/inv-203-posted.gnucash"
        self.script: list[Step] = [fill_step(step, placeholder_values(INVOICE)) for step in STEPS]
        self.position = 0
        # The question appears when this many steps are done, and stays until it is answered.
        self.question_at: int | None = None

    def run(self, call: ToolCall) -> str:
        """Do the action if it is the next one, and fail like a missing control otherwise."""
        if call.name == "look":
            return "box beside 'Billing ID' contains ''"
        if call == REFUSE_QUESTION and self.position == self.question_at:
            self.question_at = None
            return "done"
        step: Step = self.script[self.position]
        if (call.name, call.input) != (step.action, step.arguments):
            raise ToolError("expected exactly 1 control, found 0")
        self.position += 1
        if call.input.get("button") == "Save":
            shutil.copyfile(self.saved_book, self.book_path)
        return "done"

    def read_state(self) -> ScreenState:
        """Return the screen that the real run saw at this point."""
        state: ScreenState = (
            self.script[self.position].expect_before
            if self.position < len(self.script)
            else self.script[-1].expect_after
        )
        if self.position == self.question_at:
            return state.model_copy(update={"windows": [*state.windows, "Question"]})
        return state

    def open_windows(self) -> list[str]:
        """Return the titles of the open windows."""
        return self.read_state().windows

    def has_unsaved_changes(self) -> bool:
        """Tell whether a title starts with a star."""
        return any(title.startswith("*") for title in self.open_windows())

    def is_posted(self, invoice_number: str) -> bool:
        """Tell whether the bill on the screen is posted."""
        return any(f"View Bill - {invoice_number} " in title for title in self.open_windows())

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
    """Starts a planner for each repair. All of them share one list of prepared turns."""

    model = "pretend"

    def __init__(self, *turns: list[ToolCall] | Exception) -> None:
        """Prepare the turns. The last one repeats for ever."""
        self.turns = list(turns)
        self.tasks: list[str] = []
        self.received: list[ToolResult] = []
        self.rate_limit_seconds = 0.0

    def start(self, task: str) -> Planner:
        """Remember the task of a new conversation."""
        self.tasks.append(task)
        self.rate_limit_seconds = 2.0
        return self

    def next_turn(self, results: list[ToolResult]) -> Turn:
        """Return the next prepared turn."""
        self.received += results
        turn = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        if isinstance(turn, Exception):
            raise turn
        return Turn(turn, Usage(input_tokens=100, output_tokens=10), Decimal("0.01"), "tool_use")


@pytest.fixture
def screen(tmp_path: Path) -> PretendScreen:
    """Return a pretend screen on a copy of the empty book."""
    book_path: Path = tmp_path / "book.gnucash"
    shutil.copyfile(PROJECT_PATH / "samples" / "test-books.gnucash", book_path)
    return PretendScreen(book_path)


def store_of(screen: PretendScreen) -> Path:
    """Return where the steps of this test are kept."""
    return screen.book_path.parent / "steps.db"


def replay(
    screen: PretendScreen, model: PretendModel, steps: list[Step], limits: Limits = LIMITS
) -> RunRecord:
    """Save the steps and replay them, with the pretend model for repairs."""
    save_steps(store_of(screen), store_name(INVOICE), steps)
    return run_replay(
        INVOICE,
        screen.book_path,
        store_of(screen),
        screen,
        wait_seconds=0.2,
        start_planner=model.start,
        limits=limits,
    )


def test_unchanged_screen_never_starts_the_model(screen: PretendScreen) -> None:
    """The model is there, but nothing needs it."""
    model: PretendModel = PretendModel([GIVE_UP])
    record: RunRecord = replay(screen, model, STEPS)
    assert record.success, record.stop_reason
    assert record.approach == "combined"
    assert record.model_calls == 0
    assert model.tasks == []


def test_one_changed_control_is_repaired_and_the_rest_is_replayed(screen: PretendScreen) -> None:
    """The finish check of this step, and the repaired steps then need no model."""
    model: PretendModel = PretendModel([LOOK], [FILL_SHIPMENT], [FINISH])
    record: RunRecord = replay(screen, model, RENAMED_BOX)
    assert record.success, record.stop_reason
    assert len(model.tasks) == 1
    assert record.model == "pretend"
    assert record.model_calls == 3
    assert record.input_tokens == 300
    assert record.cost_dollars == Decimal("0.03")
    assert record.rate_limit_seconds == 2.0
    assert record.wrong_entries == 0
    # 30 replayed steps, of which one failed, and the three actions of the model.
    assert len(record.actions) == 33

    keep_repairs(store_name(INVOICE), record, store_of(screen))
    repaired: list[Step] = load_steps(store_of(screen), store_name(INVOICE))
    assert repaired == STEPS

    screen.position = 0
    shutil.copyfile(PROJECT_PATH / "samples" / "test-books.gnucash", screen.book_path)
    again: RunRecord = replay(screen, PretendModel([GIVE_UP]), repaired)
    assert again.success, again.stop_reason
    assert again.model_calls == 0


def test_model_is_told_the_step_and_not_the_whole_task(screen: PretendScreen) -> None:
    """The purpose, what went wrong and the screen to reach, but no other invoice value."""
    model: PretendModel = PretendModel([FILL_SHIPMENT], [FINISH])
    replay(screen, model, RENAMED_BOX)
    task: str = model.tasks[0]
    assert "Enter the shipment number: SHP-1001" in task
    assert "Reference" in task
    assert "New Bill - INV-203" in task
    assert "Fuel surcharge" not in task
    assert INVOICE.vendor not in task


def test_step_that_was_not_needed_once_is_kept(screen: PretendScreen) -> None:
    """The tip of the day was already closed, but the next fresh book shows it again."""
    screen.position = 1
    record: RunRecord = replay(screen, PretendModel([FINISH]), STEPS)
    assert record.success, record.stop_reason
    assert record.model_calls == 1
    keep_repairs(store_name(INVOICE), record, store_of(screen))
    assert load_steps(store_of(screen), store_name(INVOICE)) == STEPS


def test_unexpected_window_after_a_step_is_repaired(screen: PretendScreen) -> None:
    """The action itself worked, so it is not done a second time."""
    screen.question_at = SHIPMENT + 1
    record: RunRecord = replay(screen, PretendModel([REFUSE_QUESTION], [FINISH]), STEPS)
    assert record.success, record.stop_reason
    assert record.model_calls == 2
    # The question will not be there next time, so nothing about it may be saved.
    keep_repairs(store_name(INVOICE), record, store_of(screen))
    assert load_steps(store_of(screen), store_name(INVOICE)) == STEPS


def test_late_window_is_not_saved_as_the_expected_screen(screen: PretendScreen) -> None:
    """The screen was read just before the window changed, and finish waited for it."""

    class LateScreen(PretendScreen):
        late_reads = 0

        def run(self, call: ToolCall) -> str:
            answer: str = super().run(call)
            self.late_reads = 1 if call == CONFIRM_BILL else 0
            return answer

        def read_state(self) -> ScreenState:
            if self.late_reads > 0:
                self.late_reads -= 1
                return self.script[self.position - 1].expect_before
            return super().read_state()

    late: LateScreen = LateScreen(screen.book_path)
    model: PretendModel = PretendModel([CONFIRM_BILL], [FINISH])
    record: RunRecord = replay(late, model, steps_with(CONFIRM, button="Create"))
    assert record.success, record.stop_reason
    keep_repairs(store_name(INVOICE), record, store_of(late))
    assert load_steps(store_of(late), store_name(INVOICE)) == STEPS


def test_repair_that_leaves_the_line_is_refused(screen: PretendScreen) -> None:
    """Seen in GnuCash: the description stays on one line and the amounts go to the next.

    The column looks right and the total is right, so the wrong bill would be posted and saved.
    """

    class GridScreen(PretendScreen):
        has_left_line = False

        def run(self, call: ToolCall) -> str:
            if call.input.get("key") == "Return":
                self.has_left_line = True
                return "status bar: Tuesday 22 December 2026"
            self.has_left_line = False
            return super().run(call)

        def read_state(self) -> ScreenState:
            state: ScreenState = super().read_state()
            if self.has_left_line:
                return state.model_copy(update={"status_bar": "Tuesday 22 December 2026"})
            return state

    grid: GridScreen = GridScreen(screen.book_path)
    position: int = position_of("text", "{lines[0].description}") + 1
    leave: ToolCall = ToolCall("8", "press_key", {"key": "Return"})
    tab: ToolCall = ToolCall("9", "press_key", {"key": "Tab"})
    model: PretendModel = PretendModel([leave], [tab], [FINISH], [GIVE_UP])
    record: RunRecord = replay(grid, model, steps_with(position, key="Down"))
    assert "left the line" in model.received[2].text
    assert not record.success
    assert record.wrong_entries == 0


def test_key_that_stays_on_the_line_is_accepted(screen: PretendScreen) -> None:
    """The rule above must not stop a good repair in the grid."""
    position: int = position_of("text", "{lines[0].description}") + 1
    tab: ToolCall = ToolCall("9", "press_key", {"key": "Tab"})
    model: PretendModel = PretendModel([tab], [FINISH])
    record: RunRecord = replay(screen, model, steps_with(position, key="Down"))
    assert record.success, record.stop_reason


def test_unknown_model_is_refused_before_the_bill_is_started() -> None:
    """Its cost could not be limited, and halfway through a bill is too late to notice."""
    with pytest.raises(ValueError, match="no price"):
        make_start_planner("no key", "claude-unknown", "", [])


def test_renamed_button_is_repaired(screen: PretendScreen) -> None:
    """Confirming the bill is allowed here, because it is the step that failed."""
    steps: list[Step] = steps_with(CONFIRM, button="Create")
    record: RunRecord = replay(screen, PretendModel([CONFIRM_BILL], [FINISH]), steps)
    assert record.success, record.stop_reason


def test_model_saying_the_step_is_done_is_not_enough(screen: PretendScreen) -> None:
    """The window is still open, so the later steps must not run."""
    model: PretendModel = PretendModel([FINISH], [GIVE_UP])
    record: RunRecord = replay(screen, model, steps_with(CONFIRM, button="Create"))
    assert not record.success
    assert "the windows are" in model.received[0].text
    assert record.stop_reason.startswith(f"step {CONFIRM + 1} of 30 (click) failed")
    assert "the model gave up: it cannot be done" in record.stop_reason
    assert screen.position == CONFIRM


def test_value_that_was_never_entered_is_noticed(screen: PretendScreen) -> None:
    """Filling the Billing ID changes no title, so the screen alone would look right."""
    model: PretendModel = PretendModel([FINISH], [GIVE_UP])
    record: RunRecord = replay(screen, model, RENAMED_BOX)
    assert model.received[0].is_error
    assert "was not done" in model.received[0].text
    assert not record.success
    assert screen.position == SHIPMENT


def test_model_cannot_do_a_later_step(screen: PretendScreen) -> None:
    """Confirming the window now would lose the shipment number for good."""
    model: PretendModel = PretendModel([CONFIRM_BILL], [GIVE_UP])
    record: RunRecord = replay(screen, model, RENAMED_BOX)
    assert "blocked" in model.received[0].text
    assert screen.position == SHIPMENT
    assert not record.success


def test_repair_still_passes_the_normal_safety_check(
    screen: PretendScreen, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Posting is the step being repaired, but the total on the screen is wrong."""

    def wrong_total() -> str:
        return "$45.00"

    monkeypatch.setattr(screen, "total", wrong_total)
    position: int = position_of("item", "Post Bill")
    post: ToolCall = ToolCall("7", "choose_menu_item", {"item": "Post Bill"})
    model: PretendModel = PretendModel([post], [GIVE_UP])
    record: RunRecord = replay(screen, model, steps_with(position, item="Approve Bill"))
    assert "the total on the screen is $45.00" in model.received[0].text
    assert screen.position == position
    assert not record.success


def test_all_repairs_of_a_run_share_one_limit(screen: PretendScreen) -> None:
    """Otherwise a very different screen could cost 30 times the limit."""
    model: PretendModel = PretendModel([FILL_SHIPMENT], [FINISH], [LOOK])
    steps: list[Step] = [
        *RENAMED_BOX[:CONFIRM],
        steps_with(CONFIRM, button="Create")[CONFIRM],
        *STEPS[CONFIRM + 1 :],
    ]
    record: RunRecord = replay(screen, model, steps)
    assert len(model.tasks) == 2
    assert record.model_calls == LIMITS.model_calls
    assert "limit of 5 model calls reached" in record.stop_reason


def test_cost_limit_stops_a_repair(screen: PretendScreen) -> None:
    """The price of the calls counts as well as their number."""
    limits: Limits = Limits(model_calls=50, cost_dollars=Decimal("0.02"))
    record: RunRecord = replay(screen, PretendModel([LOOK]), RENAMED_BOX, limits)
    assert record.model_calls == 2
    assert "limit of $0.02 reached" in record.stop_reason


def test_unreachable_model_stops_the_run(screen: PretendScreen) -> None:
    """The calls made before it are still counted."""
    error: anthropic.APIConnectionError = anthropic.APIConnectionError(
        request=httpx2.Request("POST", "https://example.com")
    )
    record: RunRecord = replay(screen, PretendModel([LOOK], error), RENAMED_BOX)
    assert "the model could not be reached: APIConnectionError" in record.stop_reason
    assert record.model_calls == 1
    assert record.rate_limit_seconds == 2.0


def test_repair_is_not_saved_when_the_bill_is_wrong(screen: PretendScreen) -> None:
    """Every step went well, but the file does not hold the bill."""
    screen.saved_book = PROJECT_PATH / "samples" / "test-books.gnucash"
    record: RunRecord = replay(screen, PretendModel([FILL_SHIPMENT], [FINISH]), RENAMED_BOX)
    assert not record.success
    assert "no steps saved" in keep_repairs(store_name(INVOICE), record, store_of(screen))
    assert load_steps(store_of(screen), store_name(INVOICE)) == RENAMED_BOX
