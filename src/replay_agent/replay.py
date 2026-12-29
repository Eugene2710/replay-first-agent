"""Enter a bill by repeating the steps of an earlier verified run, without a model.

Run inside the container: python -m replay_agent.replay INV-205
"""

import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from replay_agent.entry_run import FINISHED, Screen, run_entry
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import ToolCall
from replay_agent.run_log import RunRecord, append_record
from replay_agent.safety import check_action
from replay_agent.step_store import load_steps
from replay_agent.steps import ScreenState, Step, StepError, fill_step
from replay_agent.tools import ToolError

# How long a screen may take to become as expected. A window can open late.
WAIT_SECONDS: float = 10
POLL_SECONDS: float = 0.1


def run_replay(
    invoice: Invoice,
    book_path: Path,
    store_path: Path,
    screen: Screen,
    wait_seconds: float = WAIT_SECONDS,
) -> RunRecord:
    """Enter one bill from saved steps and return the record of the run, even if it failed."""
    record: RunRecord = RunRecord(
        approach="replay",
        invoice_number=invoice.invoice_number,
        model="",
        started_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )

    def enter() -> str:
        return _replay_steps(invoice, store_path, screen, wait_seconds, record)

    run_entry(record, invoice, book_path, screen, enter)
    return record


def _replay_steps(
    invoice: Invoice, store_path: Path, screen: Screen, wait_seconds: float, record: RunRecord
) -> str:
    """Do the saved steps in order until one does not match. Return why it stopped."""
    saved: list[Step] = load_steps(store_path, len(invoice.lines))
    if not saved:
        return f"no steps are saved for invoices with {len(invoice.lines)} lines"
    try:
        # All of them before the first action, so that a bill is not left half entered.
        steps: list[Step] = [fill_step(step, invoice) for step in saved]
    except StepError as error:
        return f"the saved steps do not fit: {error}"

    for number, step in enumerate(steps, start=1):
        problem: str | None = _replay_step(step, invoice, screen, wait_seconds, record)
        if problem is not None:
            # Nothing is tried again: the action may have happened, and would then happen twice.
            return f"step {number} of {len(steps)} ({step.action}) {problem}"
    try:
        # The same last check as for the model: posted, and nothing left unsaved.
        check_action(ToolCall("finish", "finish", {}), invoice, screen)
    except ToolError as error:
        return f"all steps were done, but {error}"
    return FINISHED


def _replay_step(
    step: Step, invoice: Invoice, screen: Screen, wait_seconds: float, record: RunRecord
) -> str | None:
    """Do one step between two looks at the screen. Return what went wrong, if anything did."""
    action: dict[str, Any] = {"tool": step.action, "input": step.arguments}
    action |= {"answer": "", "is_error": True, "before": None, "after": None}
    record.actions.append(action)

    before: ScreenState | None = _wait_for_state(screen, step.expect_before, wait_seconds)
    action["before"] = _as_dict(before)
    # On an unknown screen the same action could do something else, so it is not done at all.
    if before != step.expect_before:
        action["answer"] = f"was not run, because {_difference(step.expect_before, before)}"
        return str(action["answer"])

    call: ToolCall = ToolCall("replay", step.action, step.arguments)
    try:
        # A saved step gets no extra trust: the total or an account can be wrong this time.
        check_action(call, invoice, screen)
        action["answer"] = screen.run(call)
    except ToolError as error:
        action["answer"] = f"failed: {error}"
        return str(action["answer"])
    action["is_error"] = False

    # The action can succeed and still lead somewhere else, such as to a question.
    after: ScreenState | None = _wait_for_state(screen, step.expect_after, wait_seconds)
    action["after"] = _as_dict(after)
    if after != step.expect_after:
        return f"did not lead to the saved screen: {_difference(step.expect_after, after)}"
    return None


def _wait_for_state(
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


def _difference(expected: ScreenState, seen: ScreenState | None) -> str:
    """Say in words how the screen differs from the saved one."""
    if seen is None:
        return "the screen could not be read"
    differences: list[str] = []
    if seen.windows != expected.windows:
        differences.append(f"the windows are {seen.windows}, not {expected.windows}")
    if seen.status_bar != expected.status_bar:
        differences.append(f"the status bar shows '{seen.status_bar}', not '{expected.status_bar}'")
    return " and ".join(differences)


def _as_dict(state: ScreenState | None) -> dict[str, Any] | None:
    """Return a screen in the form used by the run log."""
    return None if state is None else state.model_dump()


def main(invoice_number: str) -> int:
    """Enter one sample invoice in a fresh book from the steps in runs/steps.db."""
    # Imported here because it works only in the container, and the tests also run on the Mac.
    from replay_agent.gnucash_screen import GnuCashScreen

    invoices: dict[str, Invoice] = {
        invoice.invoice_number: invoice for invoice in load_invoices(Path("samples/invoices.json"))
    }
    invoice: Invoice = invoices[invoice_number]
    subprocess.run(["open-fresh-book"], check=True)
    book_path: Path = Path.home() / "book" / "test-books.gnucash"
    record: RunRecord = run_replay(invoice, book_path, Path("runs/steps.db"), GnuCashScreen())
    append_record(Path("runs/runs.jsonl"), record)
    print(record.model_dump_json(indent=2, exclude={"actions"}))
    return 0 if record.success else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m replay_agent.replay <invoice number>")
    sys.exit(main(sys.argv[1]))
