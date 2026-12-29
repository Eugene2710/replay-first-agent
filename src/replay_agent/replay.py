"""Enter a bill by repeating the steps of an earlier verified run.

Run inside the container: python -m replay_agent.replay INV-205
It never calls a model, and stops when a step does not fit the screen. With --repair at the end,
only that step goes to the model named in AGENT_MODEL, which costs money.
"""

import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anthropic

from replay_agent.agent import Limits
from replay_agent.entry_run import (
    FINISHED,
    Screen,
    describe_difference,
    run_entry,
    wait_for_state,
)
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import (
    REPAIR_INSTRUCTIONS,
    ClaudePlanner,
    Planner,
    ToolCall,
    Usage,
    cost_of,
)
from replay_agent.repair import REPAIR_LIMITS, StartPlanner, keep_repairs, repair_step
from replay_agent.run_log import RunRecord, append_record
from replay_agent.safety import check_action
from replay_agent.step_store import load_steps
from replay_agent.steps import ScreenState, Step, StepError, fill_step
from replay_agent.tools import REPAIR_TOOL_DEFINITIONS, ToolError

# How long a screen may take to become as expected. A window can open late.
WAIT_SECONDS: float = 10


def run_replay(
    invoice: Invoice,
    book_path: Path,
    store_path: Path,
    screen: Screen,
    wait_seconds: float = WAIT_SECONDS,
    start_planner: StartPlanner | None = None,
    limits: Limits = REPAIR_LIMITS,
) -> RunRecord:
    """Enter one bill from saved steps and return the record of the run, even if it failed.

    With `start_planner`, a step that does not fit the screen is repaired by the model.
    """
    record: RunRecord = RunRecord(
        approach="replay" if start_planner is None else "combined",
        invoice_number=invoice.invoice_number,
        model="",
        started_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )

    def enter() -> str:
        try:
            # All of them before the first action, so that a bill is not left half entered.
            steps: list[Step] = _load_filled_steps(invoice, store_path)
        except StepError as error:
            return str(error)
        for number, step in enumerate(steps, start=1):
            problem: str | None = _replay_step(step, invoice, screen, wait_seconds, record)
            if problem is None:
                continue
            reason: str = f"step {number} of {len(steps)} ({step.action}) {problem}"
            # Never simply tried again: the action may have happened, and would happen twice.
            if start_planner is None:
                return reason
            failure: str | None = repair_step(
                number, step, problem, invoice, screen, start_planner, limits, record, wait_seconds
            )
            if failure is not None:
                return f"{reason}; the repair failed: {failure}"
        try:
            # The same last check as for the model: posted, and nothing left unsaved.
            check_action(ToolCall("finish", "finish", {}), invoice, screen)
        except ToolError as error:
            return f"all steps were done, but {error}"
        return FINISHED

    run_entry(record, invoice, book_path, screen, enter)
    return record


def _load_filled_steps(invoice: Invoice, store_path: Path) -> list[Step]:
    """Return the saved steps with this invoice's values, or raise StepError."""
    saved: list[Step] = load_steps(store_path, len(invoice.lines))
    if not saved:
        raise StepError(f"no steps are saved for invoices with {len(invoice.lines)} lines")
    try:
        return [fill_step(step, invoice) for step in saved]
    except StepError as error:
        raise StepError(f"the saved steps do not fit: {error}") from error


def _replay_step(
    step: Step, invoice: Invoice, screen: Screen, wait_seconds: float, record: RunRecord
) -> str | None:
    """Do one step between two looks at the screen. Return what went wrong, if anything did."""
    action: dict[str, Any] = {"tool": step.action, "input": step.arguments}
    action |= {"answer": "", "is_error": True, "before": None, "after": None}
    record.actions.append(action)

    before: ScreenState | None = wait_for_state(screen, step.expect_before, wait_seconds)
    action["before"] = _as_dict(before)
    # On an unknown screen the same action could do something else, so it is not done at all.
    if before != step.expect_before:
        action["answer"] = f"was not run, because {describe_difference(step.expect_before, before)}"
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
    after: ScreenState | None = wait_for_state(screen, step.expect_after, wait_seconds)
    action["after"] = _as_dict(after)
    if after != step.expect_after:
        return f"did not lead to the saved screen: {describe_difference(step.expect_after, after)}"
    return None


def _as_dict(state: ScreenState | None) -> dict[str, Any] | None:
    """Return a screen in the form used by the run log."""
    return None if state is None else state.model_dump()


def make_start_planner(api_key: str, model: str) -> StartPlanner:
    """Return the function that starts a conversation with the real model for one repair."""
    # Refuses a model without a price now, and not when a bill is half entered.
    cost_of(model, Usage())
    # Retries inside the client would hide how long a rate limit made us wait.
    client: anthropic.Anthropic = anthropic.Anthropic(api_key=api_key, max_retries=0)

    def start_planner(task: str) -> Planner:
        return ClaudePlanner(client, model, task, REPAIR_INSTRUCTIONS, REPAIR_TOOL_DEFINITIONS)

    return start_planner


def main(invoice_number: str, can_repair: bool) -> int:
    """Enter one sample invoice in a fresh book from the steps in runs/steps.db."""
    # Imported here because it works only in the container, and the tests also run on the Mac.
    from replay_agent.gnucash_screen import GnuCashScreen

    start_planner: StartPlanner | None = None
    if can_repair:
        api_key: str = os.environ.get("AGENT_ANTHROPIC_API_KEY", "")
        model: str = os.environ.get("AGENT_MODEL", "")
        if not api_key or not model:
            print(
                "Set AGENT_ANTHROPIC_API_KEY and AGENT_MODEL in .env, then recreate the container."
            )
            return 2
        start_planner = make_start_planner(api_key, model)
    invoices: dict[str, Invoice] = {
        invoice.invoice_number: invoice for invoice in load_invoices(Path("samples/invoices.json"))
    }
    invoice: Invoice = invoices[invoice_number]
    subprocess.run(["open-fresh-book"], check=True)
    book_path: Path = Path.home() / "book" / "test-books.gnucash"
    store_path: Path = Path("runs/steps.db")
    record: RunRecord = run_replay(
        invoice, book_path, store_path, GnuCashScreen(), start_planner=start_planner
    )
    append_record(Path("runs/runs.jsonl"), record)
    print(record.model_dump_json(indent=2, exclude={"actions"}))
    # Without a model call nothing was repaired, and the saved steps are still right.
    if record.model_calls:
        print(keep_repairs(invoice, record, store_path))
    return 0 if record.success else 1


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--repair"]):
        sys.exit("Usage: python -m replay_agent.replay <invoice number> [--repair]")
    sys.exit(main(sys.argv[1], can_repair=len(sys.argv) == 3))
