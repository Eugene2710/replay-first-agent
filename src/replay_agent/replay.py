"""Repeat the steps of an earlier verified run, in any application.

It never calls a model by itself, and stops when a step does not fit the screen. If it is given
a way to start a planner, only that step goes to the model.
"""

from pathlib import Path
from typing import Any

from replay_agent.agent import Limits
from replay_agent.application import (
    FINISHED,
    Application,
    describe_difference,
    wait_for_state,
)
from replay_agent.planner import StartPlanner, ToolCall
from replay_agent.repair import REPAIR_LIMITS, repair_step
from replay_agent.run_log import RunRecord
from replay_agent.step_store import load_steps
from replay_agent.steps import ScreenState, Step, StepError, fill_step
from replay_agent.tools import ToolError

# How long a screen may take to become as expected. A window can open late.
WAIT_SECONDS: float = 10


def replay_steps(
    application: Application,
    store_path: Path,
    record: RunRecord,
    wait_seconds: float = WAIT_SECONDS,
    start_planner: StartPlanner | None = None,
    limits: Limits = REPAIR_LIMITS,
) -> str:
    """Do the saved steps for this task. Return why it stopped, which is FINISHED if all went well.

    With `start_planner`, a step that does not fit the screen is repaired by the model.
    """
    try:
        # All of them before the first action, so that a task is not left half done.
        steps: list[Step] = _load_filled_steps(application, store_path)
    except StepError as error:
        return str(error)
    for number, step in enumerate(steps, start=1):
        problem: str | None = _replay_step(step, application, wait_seconds, record)
        if problem is None:
            continue
        reason: str = f"step {number} of {len(steps)} ({step.action}) {problem}"
        # Never simply tried again: the action may have happened, and would happen twice.
        if start_planner is None:
            return reason
        failure: str | None = repair_step(
            number, step, problem, application, start_planner, limits, record, wait_seconds
        )
        if failure is not None:
            return f"{reason}; the repair failed: {failure}"
    try:
        # The same last check as for the model: the task is done, and nothing is left open.
        application.check_action(ToolCall("finish", "finish", {}))
    except ToolError as error:
        return f"all steps were done, but {error}"
    return FINISHED


def _load_filled_steps(application: Application, store_path: Path) -> list[Step]:
    """Return the saved steps with this task's values, or raise StepError."""
    saved: list[Step] = load_steps(store_path, application.name)
    if not saved:
        raise StepError(f"no steps are saved for '{application.name}'")
    try:
        return [fill_step(step, application.values) for step in saved]
    except StepError as error:
        raise StepError(f"the saved steps do not fit: {error}") from error


def _replay_step(
    step: Step, application: Application, wait_seconds: float, record: RunRecord
) -> str | None:
    """Do one step between two looks at the screen. Return what went wrong, if anything did."""
    action: dict[str, Any] = {
        "application": application.name,
        "tool": step.action,
        "input": step.arguments,
    }
    action |= {"answer": "", "is_error": True, "before": None, "after": None}
    record.actions.append(action)

    before: ScreenState | None = wait_for_state(application, step.expect_before, wait_seconds)
    action["before"] = _as_dict(before)
    # On an unknown screen the same action could do something else, so it is not done at all.
    if before != step.expect_before:
        action["answer"] = f"was not run, because {describe_difference(step.expect_before, before)}"
        return str(action["answer"])

    call: ToolCall = ToolCall("replay", step.action, step.arguments, is_saved=True)
    try:
        # A saved step gets no extra trust: what was right last time can be wrong this time.
        application.check_action(call)
        action["answer"] = application.run(call)
    except ToolError as error:
        action["answer"] = f"failed: {error}"
        return str(action["answer"])
    action["is_error"] = False

    # The action can succeed and still lead somewhere else, such as to a question.
    after: ScreenState | None = wait_for_state(application, step.expect_after, wait_seconds)
    action["after"] = _as_dict(after)
    if after != step.expect_after:
        return f"did not lead to the saved screen: {describe_difference(step.expect_after, after)}"
    return None


def _as_dict(state: ScreenState | None) -> dict[str, Any] | None:
    """Return a screen in the form used by the run log."""
    return None if state is None else state.model_dump()
