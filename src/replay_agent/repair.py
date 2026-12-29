"""Let the model do one saved step that no longer fits the screen, and nothing else."""

import json
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic

from replay_agent.agent import Limits, run_loop
from replay_agent.entry_run import FINISHED, Screen, describe_difference, wait_for_state
from replay_agent.invoice import Invoice
from replay_agent.planner import Planner, ToolCall
from replay_agent.run_log import RunRecord
from replay_agent.safety import check_action, check_repair_action, is_action_for_step
from replay_agent.step_store import load_steps, save_steps
from replay_agent.steps import ScreenState, Step, placeholder_values
from replay_agent.tools import ToolError

# For all repairs of one run together. A whole bill takes about 25 calls and half a cent.
REPAIR_LIMITS: Limits = Limits(model_calls=10, cost_dollars=Decimal("0.02"))

# Starts a new conversation about one task.
StartPlanner = Callable[[str], Planner]


def repair_step(
    number: int,
    step: Step,
    problem: str,
    invoice: Invoice,
    screen: Screen,
    start_planner: StartPlanner,
    limits: Limits,
    record: RunRecord,
    wait_seconds: float,
) -> str | None:
    """Let the model reach the screen this step should lead to. Return why it failed, if it did.

    `number` is the step's place in the saved steps, counted from 1.
    The last action in the record must be the failed attempt to replay the step.
    """
    first_action: int = len(record.actions) - 1

    def check(call: ToolCall) -> None:
        if call.name == "finish":
            _check_step_is_done(step, invoice, record, first_action, screen, wait_seconds)
            return
        check_repair_action(call, step)
        check_action(call, invoice, screen)

    planner: Planner = start_planner(describe_repair(step, problem, _read_or_none(screen)))
    record.model = planner.model
    try:
        reason: str = run_loop(planner, screen, limits, record, check)
    except anthropic.APIError as error:
        reason = f"the model could not be reached: {type(error).__name__}"
    finally:
        record.rate_limit_seconds += planner.rate_limit_seconds
    if reason != FINISHED:
        return reason
    # Marked here and saved later, because only the verifier can say that the repair was right.
    for action in record.actions[first_action + 1 :]:
        if not action["is_error"] and is_action_for_step(_call_of(action), step):
            action["repaired_step"] = number
    return None


def keep_repairs(invoice: Invoice, record: RunRecord, store_path: Path) -> str:
    """Save the new control names of a verified run, and say in words what was saved."""
    if not record.success:
        return "no steps saved: the run was not verified"
    line_count: int = len(invoice.lines)
    steps: list[Step] = load_steps(store_path, line_count)
    repaired: set[int] = set()
    for action in record.actions:
        # Which keys were needed depends on where the repair started, so keys are not saved.
        if "repaired_step" not in action or action["tool"] == "press_key":
            continue
        number: int = action["repaired_step"]
        step: Step = steps[number - 1]
        # Only the control. The value stays a placeholder, and the screens stay as they were: a
        # question that appeared once, or a window that opened late, must not be expected again.
        control: dict[str, str] = {
            name: value for name, value in action["input"].items() if name not in ("text", "date")
        }
        steps[number - 1] = step.model_copy(update={"arguments": step.arguments | control})
        repaired.add(number)
    if not repaired:
        return "no steps saved: no control has a new name"
    save_steps(store_path, line_count, steps)
    return f"repaired steps saved: {sorted(repaired)}"


def describe_repair(step: Step, problem: str, seen: ScreenState | None) -> str:
    """Return the task for the model: this step only, without the rest of the invoice."""
    failed: str = json.dumps({"tool": step.action, "input": step.arguments}, ensure_ascii=False)
    now: str = "It could not be read." if seen is None else seen.model_dump_json()
    return (
        f"The step: {step.intent}\n"
        f"The saved action: {failed}\n"
        f"What happened: it {problem}\n"
        f"The screen now: {now}\n"
        f"The screen to reach: {step.expect_after.model_dump_json()}"
    )


def _check_step_is_done(
    step: Step,
    invoice: Invoice,
    record: RunRecord,
    first_action: int,
    screen: Screen,
    wait_seconds: float,
) -> None:
    """Raise unless the screen shows that the step is done, whatever the model says."""
    seen: ScreenState | None = wait_for_state(screen, step.expect_after, wait_seconds)
    if seen != step.expect_after:
        difference: str = describe_difference(step.expect_after, seen)
        raise ToolError(f"the step is not done: {difference}")
    _check_line_was_not_left(step, invoice, record.actions[first_action + 1 :])
    # Filling a box such as Billing ID changes neither a title nor the status bar. The screen
    # then looks right although the value is missing, so the action itself must have worked.
    is_visible: bool = step.expect_before != step.expect_after
    enters_value: bool = "text" in step.arguments or "date" in step.arguments
    if is_visible and not enters_value:
        return
    # This includes the replayed action, which may have worked and led to an unexpected window.
    for action in record.actions[first_action:]:
        if not action["is_error"] and is_action_for_step(_call_of(action), step):
            return
    raise ToolError(f"the step was not done: no successful {step.action} for '{step.intent}'")


def _check_line_was_not_left(step: Step, invoice: Invoice, actions: list[dict[str, Any]]) -> None:
    """Raise if a key moved to another invoice line, unless that is what the step is for."""
    # The next line has the same columns, so the status bar looks right there too. The values
    # would be split over two lines, and the total would still be right, so it would be posted.
    # Between two lines the grid always passes the date column, which shows the bill's date.
    date: str = placeholder_values(invoice)["{invoice_date_in_words}"]
    if date in (step.expect_before.status_bar, step.expect_after.status_bar):
        return
    for action in actions:
        after: dict[str, Any] | None = action["after"]
        if action["tool"] == "press_key" and (after is None or after["status_bar"] == date):
            raise ToolError("a key left the line that is being entered, so give up")


def _call_of(action: dict[str, Any]) -> ToolCall:
    """Return a logged action in the form that the safety check reads."""
    return ToolCall("", action["tool"], action["input"])


def _read_or_none(screen: Screen) -> ScreenState | None:
    """Return what the screen shows, or None if it cannot be read."""
    try:
        return screen.read_state()
    except ToolError:
        return None
