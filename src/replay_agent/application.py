"""What the engine needs from an application, and how it waits for a screen.

The engine (agent, replay, repair, steps, step_store) uses only this interface. Everything that
is true for just one application, such as GnuCash or the carrier website, is behind it.
"""

import time
from typing import Any, Protocol

from replay_agent.planner import ToolCall
from replay_agent.run_log import RunRecord
from replay_agent.steps import ScreenState, Step
from replay_agent.tools import ToolError

# The stop reason of a run that did everything it wanted to do. The verifier still decides.
FINISHED: str = "finished"
POLL_SECONDS: float = 0.1


class Application(Protocol):
    """One task in one application: how to do it, what is allowed and what to save."""

    @property
    def name(self) -> str:
        """Return the name under which the steps are saved."""

    @property
    def values(self) -> dict[str, str]:
        """Return the value of every placeholder for this task."""

    def run(self, call: ToolCall) -> str:
        """Do an action and return what the model should know. Raise ToolError if it fails."""

    def read_state(self) -> ScreenState:
        """Return what the screen shows now, so that a replay can compare it."""

    def check_action(self, call: ToolCall) -> None:
        """Raise ToolError unless this action is allowed now. Finish needs the task to be done."""

    def check_repair_action(self, call: ToolCall, step: Step) -> None:
        """Raise ToolError if this action belongs to another step than the one being repaired."""

    def check_repair_result(self, step: Step, actions: list[dict[str, Any]]) -> None:
        """Raise ToolError if a repair went wrong in a way that the screen does not show."""

    def is_action_for_step(self, call: ToolCall, step: Step) -> bool:
        """Tell whether an action does what this step was saved for."""

    def control_to_save(self, call: ToolCall) -> dict[str, str]:
        """Return the arguments that name the control, or nothing if they must not be saved."""

    def make_steps(self, record: RunRecord) -> list[Step]:
        """Turn a verified run into steps with placeholders, or raise StepError."""


def wait_for_state(
    application: Application, expected: ScreenState, wait_seconds: float
) -> ScreenState | None:
    """Read the screen until it is as expected or time is up. Return the last one read."""
    # A late window is not a changed screen, so one look is not enough to call it different.
    deadline: float = time.monotonic() + wait_seconds
    while True:
        # None does not match, so an unreadable screen is read again or reported.
        state: ScreenState | None = read_state_or_none(application)
        if state == expected or time.monotonic() > deadline:
            return state
        time.sleep(POLL_SECONDS)


def read_state_or_none(application: Application) -> ScreenState | None:
    """Return what the screen shows, or None if it cannot be read at this moment."""
    try:
        return application.read_state()
    except ToolError:
        return None


def describe_difference(expected: ScreenState, seen: ScreenState | None) -> str:
    """Say in words how the screen differs from the saved one."""
    if seen is None:
        return "the screen could not be read"
    differences: list[str] = []
    if seen.windows != expected.windows:
        differences.append(f"the windows are {seen.windows}, not {expected.windows}")
    if seen.status_bar != expected.status_bar:
        differences.append(f"the status bar shows '{seen.status_bar}', not '{expected.status_bar}'")
    return " and ".join(differences)
