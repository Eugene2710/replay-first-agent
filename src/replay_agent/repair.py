"""Let the model do one saved step that no longer fits the screen, and nothing else."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from replay_agent.agent import Limits, run_loop
from replay_agent.application import (
    FINISHED,
    Application,
    describe_difference,
    read_state_or_none,
    wait_for_state,
)
from replay_agent.planner import Planner, StartPlanner, ToolCall
from replay_agent.run_log import RunRecord
from replay_agent.step_store import load_steps, save_steps
from replay_agent.steps import VALUE_ARGUMENTS, ScreenState, Step
from replay_agent.tools import ToolError

# For all repairs of one run together. A whole task can take about 25 calls and half a cent.
REPAIR_LIMITS: Limits = Limits(model_calls=10, cost_dollars=Decimal("0.02"))


def repair_step(
    number: int,
    step: Step,
    problem: str,
    application: Application,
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
            _check_step_is_done(step, application, record, first_action, wait_seconds)
            return
        application.check_repair_action(call, step)
        application.check_action(call)

    planner: Planner = start_planner(
        describe_repair(step, problem, read_state_or_none(application))
    )
    reason: str = run_loop(planner, application, limits, record, check)
    if reason != FINISHED:
        return reason
    # Marked here and saved later, because only the verifier can say that the repair was right.
    for action in record.actions[first_action + 1 :]:
        call: ToolCall = _call_of(action)
        if not action["is_error"] and application.is_action_for_step(call, step):
            action["repaired_step"] = number
            action["new_control"] = application.control_to_save(call)
    return None


def keep_repairs(application_name: str, record: RunRecord, store_path: Path) -> str:
    """Save the new control names of a verified run, and say in words what was saved."""
    if not record.success:
        return "no steps saved: the run was not verified"
    steps: list[Step] = load_steps(store_path, application_name)
    repaired: set[int] = set()
    for action in record.actions:
        if action["application"] != application_name or not action.get("new_control"):
            continue
        number: int = action["repaired_step"]
        step: Step = steps[number - 1]
        # Only the control. The value stays a placeholder, and the screens stay as they were: a
        # question that appeared once, or a window that opened late, must not be expected again.
        steps[number - 1] = step.model_copy(
            update={"arguments": step.arguments | action["new_control"]}
        )
        repaired.add(number)
    if not repaired:
        return "no steps saved: no control has a new name"
    save_steps(store_path, application_name, steps)
    return f"repaired steps saved for '{application_name}': {sorted(repaired)}"


def describe_repair(step: Step, problem: str, seen: ScreenState | None) -> str:
    """Return the task for the model: this step only, without the rest of the task."""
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
    application: Application,
    record: RunRecord,
    first_action: int,
    wait_seconds: float,
) -> None:
    """Raise unless the screen shows that the step is done, whatever the model says."""
    seen: ScreenState | None = wait_for_state(application, step.expect_after, wait_seconds)
    if seen != step.expect_after:
        difference: str = describe_difference(step.expect_after, seen)
        raise ToolError(f"the step is not done: {difference}")
    application.check_repair_result(step, record.actions[first_action + 1 :])
    # Filling a box can change neither a title nor the status bar. The screen then looks right
    # although the value is missing, so the action itself must have worked.
    is_visible: bool = step.expect_before != step.expect_after
    enters_value: bool = any(name in step.arguments for name in VALUE_ARGUMENTS)
    if is_visible and not enters_value:
        return
    # This includes the replayed action, which may have worked and led to an unexpected window.
    for action in record.actions[first_action:]:
        if not action["is_error"] and application.is_action_for_step(_call_of(action), step):
            return
    raise ToolError(f"the step was not done: no successful {step.action} for '{step.intent}'")


def _call_of(action: dict[str, Any]) -> ToolCall:
    """Return a logged action in the form that the safety check reads."""
    return ToolCall("", action["tool"], action["input"])
