"""Enter a sample invoice in GnuCash, without the website.

Run inside the container:
python -m replay_agent.enter_bill script INV-203            fixed steps, no model at all
python -m replay_agent.enter_bill agent INV-203             the model does the whole bill
python -m replay_agent.enter_bill replay INV-205            saved steps, no model at all
python -m replay_agent.enter_bill replay INV-205 --repair   a step that does not fit goes to it
The model is the one named in AGENT_MODEL, and costs money.
"""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from replay_agent.agent import Limits, keep_steps, run_loop
from replay_agent.application import FINISHED
from replay_agent.entry_run import run_entry
from replay_agent.gnucash_bill import NO_NEW_NAMES, GnuCashBill, Screen
from replay_agent.gnucash_tools import (
    INSTRUCTIONS,
    REPAIR_INSTRUCTIONS,
    REPAIR_TOOL_DEFINITIONS,
    TOOL_DEFINITIONS,
)
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import Planner, StartPlanner, make_start_planner
from replay_agent.repair import REPAIR_LIMITS, keep_repairs
from replay_agent.replay import WAIT_SECONDS, replay_steps
from replay_agent.run_log import RunRecord, append_record

BOOK_PATH: Path = Path.home() / "book" / "test-books.gnucash"
STORE_PATH: Path = Path("runs/steps.db")
LOG_PATH: Path = Path("runs/runs.jsonl")


def run_script(
    invoice: Invoice, book_path: Path, screen: Screen, operate: Callable[[Invoice], None]
) -> RunRecord:
    """Enter one bill with fixed steps. Return the record of the run, whether it worked or not."""
    record: RunRecord = start_record("script only", invoice.invoice_number)

    def enter() -> str:
        # Raises when the screen is not as expected, which run_entry turns into the stop reason.
        operate(invoice)
        return FINISHED

    run_entry(record, invoice, book_path, screen, enter)
    return record


def run_agent(
    invoice: Invoice,
    book_path: Path,
    planner: Planner,
    screen: Screen,
    limits: Limits,
    approved_names: Mapping[str, str] = NO_NEW_NAMES,
) -> RunRecord:
    """Let the model enter one bill. Return the record of the run, whether it worked or not."""
    record: RunRecord = start_record("agent only", invoice.invoice_number)
    record.model = planner.model
    bill: GnuCashBill = GnuCashBill(invoice, screen, approved_names)

    def enter() -> str:
        return run_loop(planner, bill, limits, record, bill.check_action)

    run_entry(record, invoice, book_path, screen, enter)
    return record


def run_replay(
    invoice: Invoice,
    book_path: Path,
    store_path: Path,
    screen: Screen,
    wait_seconds: float = WAIT_SECONDS,
    start_planner: StartPlanner | None = None,
    limits: Limits = REPAIR_LIMITS,
    approved_names: Mapping[str, str] = NO_NEW_NAMES,
) -> RunRecord:
    """Enter one bill from saved steps. Return the record of the run, even if it failed."""
    record: RunRecord = start_record(
        "replay" if start_planner is None else "combined", invoice.invoice_number
    )
    bill: GnuCashBill = GnuCashBill(invoice, screen, approved_names)

    def enter() -> str:
        return replay_steps(bill, store_path, record, wait_seconds, start_planner, limits)

    run_entry(record, invoice, book_path, screen, enter)
    return record


def start_record(approach: str, invoice_number: str) -> RunRecord:
    """Return the record of a run that starts now."""
    return RunRecord(
        approach=approach,
        invoice_number=invoice_number,
        model="",
        started_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )


def describe_task(invoice: Invoice) -> str:
    """Return the task for the model. The agreed price is left out: code has checked it."""
    return "Enter this invoice:\n" + invoice.model_dump_json(exclude={"agreed_price"}, indent=2)


def read_model_settings() -> tuple[str, str]:
    """Return the key and the name of the model, or stop the program if one is missing."""
    api_key: str = os.environ.get("AGENT_ANTHROPIC_API_KEY", "")
    model: str = os.environ.get("AGENT_MODEL", "")
    if not api_key or not model:
        sys.exit("Set AGENT_ANTHROPIC_API_KEY and AGENT_MODEL in .env, then recreate the container")
    return api_key, model


def open_fresh_book() -> Screen:
    """Open GnuCash on a fresh copy of the test book."""
    # Imported here because it works only in the container, and the tests also run on the Mac.
    from replay_agent.gnucash_screen import GnuCashScreen

    subprocess.run(["open-fresh-book"], check=True)
    return GnuCashScreen()


def report(record: RunRecord) -> None:
    """Add the run to the log, and print everything but the single actions."""
    append_record(LOG_PATH, record)
    print(record.model_dump_json(indent=2, exclude={"actions"}))


def main() -> int:
    """Enter one sample invoice in a fresh book."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser()
    parser.add_argument("approach", choices=["script", "agent", "replay"])
    parser.add_argument("invoice_number")
    parser.add_argument("--repair", action="store_true", help="only with replay, may cost money")
    options: argparse.Namespace = parser.parse_args()
    if options.approach != "replay" and options.repair:
        parser.error("--repair works only with replay")
    invoices: dict[str, Invoice] = {
        invoice.invoice_number: invoice for invoice in load_invoices(Path("samples/invoices.json"))
    }
    invoice: Invoice = invoices[options.invoice_number]
    record: RunRecord
    screen: Screen
    if options.approach == "script":
        # Imported here for the same reason as in open_fresh_book.
        from replay_agent.fixed_script import operate_gnucash

        record = run_script(invoice, BOOK_PATH, open_fresh_book(), operate_gnucash)
        report(record)
        return 0 if record.success else 1
    if options.approach == "agent":
        api_key, model = read_model_settings()
        start: StartPlanner = make_start_planner(api_key, model, INSTRUCTIONS, TOOL_DEFINITIONS)
        screen = open_fresh_book()
        record = run_agent(invoice, BOOK_PATH, start(describe_task(invoice)), screen, Limits())
        report(record)
        print(keep_steps(GnuCashBill(invoice, screen), record, STORE_PATH))
        return 0 if record.success else 1

    start_repair: StartPlanner | None = None
    if options.repair:
        start_repair = make_start_planner(
            *read_model_settings(), REPAIR_INSTRUCTIONS, REPAIR_TOOL_DEFINITIONS
        )
    screen = open_fresh_book()
    record = run_replay(invoice, BOOK_PATH, STORE_PATH, screen, start_planner=start_repair)
    report(record)
    # Without a model call nothing was repaired, and the saved steps are still right.
    if record.model_calls:
        print(keep_repairs(GnuCashBill(invoice, screen).name, record, STORE_PATH))
    return 0 if record.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
