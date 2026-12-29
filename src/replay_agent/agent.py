"""Let a model enter a bill by choosing one action after another: the "agent only" approach.

Run inside the container: python -m replay_agent.agent INV-203
"""

import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

import anthropic

from replay_agent.entry_checks import (
    EntryError,
    check_may_enter,
    count_wrong_entries,
    find_entry_problems,
)
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import ClaudePlanner, Planner, ToolCall, ToolResult, Turn
from replay_agent.run_log import RunRecord, append_record
from replay_agent.safety import ScreenFacts, check_action
from replay_agent.step_store import save_steps
from replay_agent.steps import ScreenState, Step, StepError, make_steps
from replay_agent.tools import ToolError
from replay_agent.verifier import count_records


class Screen(ScreenFacts, Protocol):
    """The application being operated."""

    def run(self, call: ToolCall) -> str:
        """Do an action and return what the model should know. Raise ToolError if it fails."""

    def read_state(self) -> ScreenState:
        """Return what the screen shows now, so that a later replay can compare it."""


@dataclass(frozen=True)
class Limits:
    """When to stop a run that does not finish by itself."""

    model_calls: int = 60
    cost_dollars: Decimal = Decimal("0.10")


def run_agent(
    invoice: Invoice, book_path: Path, planner: Planner, screen: Screen, limits: Limits
) -> RunRecord:
    """Enter one bill and return the record of the run, whether it worked or not."""
    records_before: dict[str, int] = count_records(book_path)
    record: RunRecord = RunRecord(
        approach="agent only",
        invoice_number=invoice.invoice_number,
        model=planner.model,
        started_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    try:
        check_may_enter(invoice, book_path, screen.has_unsaved_changes())
    except EntryError as error:
        # A refused invoice is logged like any other run, and shows that no model was called.
        record.stop_reason = f"refused: {error}"
        return record
    start: float = time.monotonic()
    try:
        record.stop_reason = _run_loop(invoice, planner, screen, limits, record)
    except anthropic.APIError as error:
        record.stop_reason = f"the model could not be reached: {type(error).__name__}"
    except Exception as error:
        # Whatever went wrong, the calls made so far were paid for and something may be saved.
        record.stop_reason = f"stopped by an error: {type(error).__name__}: {error}"
    record.seconds = time.monotonic() - start
    record.rate_limit_seconds = planner.rate_limit_seconds

    # Look at the file after every run. The model may say it is finished when it is not, and a
    # run that stopped early may still have saved something wrong.
    try:
        problems: list[str] = find_entry_problems(invoice, book_path, records_before)
        record.wrong_entries = count_wrong_entries(invoice, book_path, records_before)
    except Exception as error:
        problems = [f"the book could not be checked: {type(error).__name__}: {error}"]
        # Always reported, because the number of wrong entries is then unknown.
        record.stop_reason += f"; {problems[0]}"
    record.success = record.stop_reason == "finished" and not problems
    if problems and record.stop_reason == "finished":
        record.stop_reason = f"the saved bill is wrong: {'; '.join(problems)}"
    return record


def _run_loop(
    invoice: Invoice, planner: Planner, screen: Screen, limits: Limits, record: RunRecord
) -> str:
    """Ask for actions and run them until something says stop. Return the reason."""
    results: list[ToolResult] = []
    state: dict[str, Any] | None = _read_state(screen)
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
            result: ToolResult = _run_action(call, invoice, screen, results)
            results.append(result)
            before: dict[str, Any] | None = state
            # Looking changes nothing, and reading the screen again takes about 0.1 seconds.
            if call.name != "look":
                state = _read_state(screen)
            record.actions.append(
                {"tool": call.name, "input": call.input}
                | {"answer": result.text, "is_error": result.is_error}
                | {"before": before, "after": state}
            )
            if call.name == "give_up" and not result.is_error:
                return f"the model gave up: {call.input['reason']}"
            if call.name == "finish" and not result.is_error:
                return "finished"


def _run_action(
    call: ToolCall, invoice: Invoice, screen: Screen, earlier: list[ToolResult]
) -> ToolResult:
    """Check and run one action, and turn a failure into an answer for the model."""
    # The model chose all actions of a turn together, before it knew that one would fail.
    if any(result.is_error for result in earlier):
        return ToolResult(call.call_id, "not run, because an earlier action failed", True)
    try:
        check_action(call, invoice, screen)
        if call.name in ("finish", "give_up"):
            return ToolResult(call.call_id, "accepted", False)
        return ToolResult(call.call_id, screen.run(call), False)
    except ToolError as error:
        return ToolResult(call.call_id, str(error), True)


def _read_state(screen: Screen) -> dict[str, Any] | None:
    """Return what the screen shows, or None if it cannot be read."""
    # Not an error for the model: the action worked, and it would do the same action again.
    # A run with a missing screen is not saved as steps.
    try:
        return screen.read_state().model_dump()
    except ToolError:
        return None


def _add_to_record(record: RunRecord, turn: Turn) -> None:
    """Add the tokens and the cost of one model call."""
    record.model_calls += 1
    record.input_tokens += turn.usage.input_tokens
    record.cache_write_tokens += turn.usage.cache_write_tokens
    record.cache_read_tokens += turn.usage.cache_read_tokens
    record.output_tokens += turn.usage.output_tokens
    record.cost_dollars += turn.cost


def keep_steps(invoice: Invoice, record: RunRecord, store_path: Path) -> str:
    """Save the steps of a verified run, and say in words what was saved."""
    try:
        # Complete before the store is opened, so a run that does not fit leaves it untouched.
        steps: list[Step] = make_steps(invoice, record)
    except StepError as error:
        return f"no steps saved: {error}"
    save_steps(store_path, len(invoice.lines), steps)
    return f"{len(steps)} steps saved for invoices with {len(invoice.lines)} lines"


def describe_task(invoice: Invoice) -> str:
    """Return the task for the model. The agreed price is left out: code has checked it."""
    return "Enter this invoice:\n" + invoice.model_dump_json(exclude={"agreed_price"}, indent=2)


def main(invoice_number: str) -> int:
    """Enter one sample invoice in a fresh book with the model named in AGENT_MODEL."""
    # Imported here because it works only in the container, and the tests also run on the Mac.
    from replay_agent.gnucash_screen import GnuCashScreen

    api_key: str = os.environ.get("AGENT_ANTHROPIC_API_KEY", "")
    model: str = os.environ.get("AGENT_MODEL", "")
    if not api_key or not model:
        print("Set AGENT_ANTHROPIC_API_KEY and AGENT_MODEL in .env, then recreate the container.")
        return 2
    invoices: dict[str, Invoice] = {
        invoice.invoice_number: invoice for invoice in load_invoices(Path("samples/invoices.json"))
    }
    invoice: Invoice = invoices[invoice_number]
    subprocess.run(["open-fresh-book"], check=True)
    screen: GnuCashScreen = GnuCashScreen()
    # Retries inside the client would hide how long a rate limit made us wait.
    client: anthropic.Anthropic = anthropic.Anthropic(api_key=api_key, max_retries=0)
    planner: ClaudePlanner = ClaudePlanner(client, model, describe_task(invoice))
    book_path: Path = Path.home() / "book" / "test-books.gnucash"
    record: RunRecord = run_agent(invoice, book_path, planner, screen, Limits())
    append_record(Path("runs/runs.jsonl"), record)
    print(record.model_dump_json(indent=2, exclude={"actions"}))
    print(keep_steps(invoice, record, Path("runs/steps.db")))
    return 0 if record.success else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m replay_agent.agent <invoice number>")
    sys.exit(main(sys.argv[1]))
