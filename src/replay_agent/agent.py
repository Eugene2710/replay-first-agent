"""Let a model do a task by choosing one action after another.

Used for a whole task (the "agent only" approach) and, with stricter checks, to repair one step.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic

from replay_agent.application import FINISHED, Application, read_state_or_none
from replay_agent.planner import Planner, ToolCall, ToolResult, Turn
from replay_agent.run_log import RunRecord
from replay_agent.step_store import save_steps
from replay_agent.steps import ScreenState, Step, StepError
from replay_agent.tools import ToolError


@dataclass(frozen=True)
class Limits:
    """When to stop a run that does not finish by itself."""

    model_calls: int = 60
    cost_dollars: Decimal = Decimal("0.10")


def run_loop(
    planner: Planner,
    application: Application,
    limits: Limits,
    record: RunRecord,
    check: Callable[[ToolCall], None],
) -> str:
    """Ask for actions and run them until something says stop. Return the reason.

    `check` raises ToolError to block an action, and also decides whether finish is accepted.
    """
    record.model = planner.model
    try:
        return _ask_and_act(planner, application, limits, record, check)
    except anthropic.APIError as error:
        return f"the model could not be reached: {type(error).__name__}"
    finally:
        # Added, because one run can hold several conversations.
        record.rate_limit_seconds += planner.rate_limit_seconds


def _ask_and_act(
    planner: Planner,
    application: Application,
    limits: Limits,
    record: RunRecord,
    check: Callable[[ToolCall], None],
) -> str:
    """Do the work of run_loop, without handling a model that cannot be reached."""
    results: list[ToolResult] = []
    state: dict[str, Any] | None = _read_as_dict(application)
    while True:
        # Checked before each call, so a run can go over the cost limit by one call at most.
        if record.model_calls >= limits.model_calls:
            return f"limit of {limits.model_calls} model calls reached"
        if record.cost_dollars >= limits.cost_dollars:
            return f"limit of ${limits.cost_dollars} reached"

        turn: Turn = planner.next_turn(results)
        _add_to_record(record, turn)
        if not turn.calls:
            return f"the model stopped without an action ({turn.stop_reason})"

        results = []
        for call in turn.calls:
            result: ToolResult = _run_action(call, application, results, check)
            results.append(result)
            before: dict[str, Any] | None = state
            # Looking changes nothing, and reading the screen again takes about 0.1 seconds.
            if call.name != "look":
                state = _read_as_dict(application)
            record.actions.append(
                {"application": application.name, "tool": call.name, "input": call.input}
                | {"answer": result.text, "is_error": result.is_error}
                | {"before": before, "after": state}
            )
            if call.name == "give_up" and not result.is_error:
                return f"the model gave up: {call.input['reason']}"
            if call.name == "finish" and not result.is_error:
                return FINISHED


def _run_action(
    call: ToolCall,
    application: Application,
    earlier: list[ToolResult],
    check: Callable[[ToolCall], None],
) -> ToolResult:
    """Check and run one action, and turn a failure into an answer for the model."""
    # The model chose all actions of a turn together, before it knew that one would fail.
    if any(result.is_error for result in earlier):
        return ToolResult(call.call_id, "not run, because an earlier action failed", True)
    try:
        check(call)
        if call.name in ("finish", "give_up"):
            return ToolResult(call.call_id, "accepted", False)
        return ToolResult(call.call_id, application.run(call), False)
    except ToolError as error:
        return ToolResult(call.call_id, str(error), True)


def _read_as_dict(application: Application) -> dict[str, Any] | None:
    """Return what the screen shows, or None if it cannot be read."""
    # Not an error for the model: the action worked, and it would do the same action again.
    # A run with a missing screen is not saved as steps.
    state: ScreenState | None = read_state_or_none(application)
    return None if state is None else state.model_dump()


def _add_to_record(record: RunRecord, turn: Turn) -> None:
    """Add the tokens and the cost of one model call."""
    record.model_calls += 1
    record.input_tokens += turn.usage.input_tokens
    record.cache_write_tokens += turn.usage.cache_write_tokens
    record.cache_read_tokens += turn.usage.cache_read_tokens
    record.output_tokens += turn.usage.output_tokens
    record.cost_dollars += turn.cost


def keep_steps(application: Application, record: RunRecord, store_path: Path) -> str:
    """Save the steps of a verified run, and say in words what was saved."""
    # One run can operate several applications, and each has its own steps.
    own_actions: list[dict[str, Any]] = [
        action for action in record.actions if action["application"] == application.name
    ]
    try:
        # Complete before the store is opened, so a run that does not fit leaves it untouched.
        steps: list[Step] = application.make_steps(
            record.model_copy(update={"actions": own_actions})
        )
    except StepError as error:
        return f"no steps saved: {error}"
    save_steps(store_path, application.name, steps)
    return f"{len(steps)} steps saved for '{application.name}'"
