"""Run one entry of a bill and measure it, the same way for every approach being compared."""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from replay_agent.entry_checks import (
    EntryError,
    check_may_enter,
    count_wrong_entries,
    find_entry_problems,
)
from replay_agent.invoice import Invoice
from replay_agent.planner import ToolCall
from replay_agent.run_log import RunRecord
from replay_agent.safety import ScreenFacts
from replay_agent.steps import ScreenState
from replay_agent.tools import ToolError
from replay_agent.verifier import count_records

# The stop reason of a run that did everything it wanted to do. The verifier still decides.
FINISHED: str = "finished"
POLL_SECONDS: float = 0.1


class Screen(ScreenFacts, Protocol):
    """The application being operated."""

    def run(self, call: ToolCall) -> str:
        """Do an action and return what the model should know. Raise ToolError if it fails."""

    def read_state(self) -> ScreenState:
        """Return what the screen shows now, so that a replay can compare it."""


def run_entry(
    record: RunRecord,
    invoice: Invoice,
    book_path: Path,
    screen: Screen,
    enter: Callable[[], str],
) -> None:
    """Check the invoice, enter it, verify the saved file and complete the record.

    `enter` operates the screen and returns why it stopped, which is FINISHED if all went well.
    """
    try:
        records_before: dict[str, int] = count_records(book_path)
        check_may_enter(invoice, book_path, screen.has_unsaved_changes())
    except EntryError as error:
        # A refused invoice is logged like any other run, and shows that no model was called.
        record.stop_reason = f"refused: {error}"
        return
    except Exception as error:
        # The screen or the book could not be read. Nothing was entered, but the run is logged.
        record.stop_reason = f"stopped before entering: {type(error).__name__}: {error}"
        return
    start: float = time.monotonic()
    try:
        record.stop_reason = enter()
    except Exception as error:
        # Whatever went wrong, the calls made so far were paid for and something may be saved.
        record.stop_reason = f"stopped by an error: {type(error).__name__}: {error}"
    record.seconds = time.monotonic() - start

    # Look at the file after every run. The model may say it is finished when it is not, and a
    # run that stopped early may still have saved something wrong.
    try:
        problems: list[str] = find_entry_problems(invoice, book_path, records_before)
        record.wrong_entries = count_wrong_entries(invoice, book_path, records_before)
    except Exception as error:
        problems = [f"the book could not be checked: {type(error).__name__}: {error}"]
        # Always reported, because the number of wrong entries is then unknown.
        record.stop_reason += f"; {problems[0]}"
    record.success = record.stop_reason == FINISHED and not problems
    if problems and record.stop_reason == FINISHED:
        record.stop_reason = f"the saved bill is wrong: {'; '.join(problems)}"


def wait_for_state(
    screen: Screen, expected: ScreenState, wait_seconds: float
) -> ScreenState | None:
    """Read the screen until it is as expected or time is up. Return the last one read."""
    # A late window is not a changed screen, so one look is not enough to call it different.
    deadline: float = time.monotonic() + wait_seconds
    while True:
        state: ScreenState | None = None
        try:
            state = screen.read_state()
        except ToolError:
            # Unreadable for the moment. It does not match, so it is read again or reported.
            pass
        if state == expected or time.monotonic() > deadline:
            return state
        time.sleep(POLL_SECONDS)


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
