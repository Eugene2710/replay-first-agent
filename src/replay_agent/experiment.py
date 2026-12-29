"""Compare the three approaches on unchanged and changed screens of the real GnuCash.

Start it on the Mac with ./scripts/run_experiment.sh, which uses a container of its own. The
"agent only" and "combined" runs call the model and cost money.
"""

import argparse
import subprocess
import tempfile
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path

from replay_agent.agent import Limits
from replay_agent.enter_bill import (
    BOOK_PATH,
    describe_task,
    open_fresh_book,
    read_model_settings,
    run_agent,
    run_replay,
    run_script,
    start_record,
)
from replay_agent.gnucash_bill import NO_NEW_NAMES, Screen
from replay_agent.gnucash_steps import store_name
from replay_agent.gnucash_tools import (
    INSTRUCTIONS,
    REPAIR_INSTRUCTIONS,
    REPAIR_TOOL_DEFINITIONS,
    TOOL_DEFINITIONS,
)
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.planner import Planner, StartPlanner, make_start_planner
from replay_agent.repair import keep_repairs
from replay_agent.run_log import RunRecord, append_record
from replay_agent.step_store import save_steps
from replay_agent.steps import Step

SCRIPT: str = "script only"
AGENT: str = "agent only"
COMBINED: str = "combined"
# The run after a repair, which shows whether the repair was kept.
NEXT_RUN: str = "combined, next run"

# No model call is made in a run that has cost this much.
RUN_COST_LIMIT: Decimal = Decimal("0.02")
AGENT_LIMITS: Limits = Limits(cost_dollars=RUN_COST_LIMIT)
REPAIR_LIMITS: Limits = Limits(model_calls=10, cost_dollars=RUN_COST_LIMIT)

# GnuCash reads the window for a new bill from this file, so a label changed here is really shown.
LAYOUT_PATH: Path = Path("/usr/share/gnucash/gtkbuilder/dialog-invoice.glade")
OLD_LABEL: str = "Billing ID"
NEW_LABEL: str = "Reference"
# Learned by one verified run of Claude Haiku 5.5 on INV-203. It cost $0.0046.
STEPS_PATH: Path = Path("tests/data/steps-from-inv-203.jsonl")
TIP_WINDOW: str = "GnuCash Tip Of The Day"


@dataclass(frozen=True)
class ScreenChange:
    """One way in which the screen differs from the day the steps were learned."""

    name: str
    is_tip_closed: bool = False
    box_label: str = OLD_LABEL
    # The safety check accepts these. The model knows about them only if it is told.
    approved_names: Mapping[str, str] = NO_NEW_NAMES
    is_model_told: bool = False


UNCHANGED: ScreenChange = ScreenChange("unchanged")
TIP_CLOSED: ScreenChange = ScreenChange("tip already closed", is_tip_closed=True)
RENAMED: ScreenChange = ScreenChange("box renamed, not approved", box_label=NEW_LABEL)
RENAMED_APPROVED: ScreenChange = ScreenChange(
    "box renamed, approved", box_label=NEW_LABEL, approved_names={NEW_LABEL: OLD_LABEL}
)
RENAMED_TOLD: ScreenChange = replace(
    RENAMED_APPROVED, name="box renamed, approved, model told", is_model_told=True
)
SCREENS: tuple[ScreenChange, ...] = (
    UNCHANGED,
    TIP_CLOSED,
    RENAMED,
    RENAMED_APPROVED,
    RENAMED_TOLD,
)

Order = list[tuple[ScreenChange, str]]


def make_order(runs: int) -> Order:
    """Return every run to do, one after another."""
    approaches: list[str] = [SCRIPT, AGENT, COMBINED]
    order: Order = []
    for repeat in range(runs):
        # Take turns, so that a computer that gets slower does not count against one approach.
        first: int = repeat % len(approaches)
        for change in SCREENS:
            for approach in approaches[first:] + approaches[:first]:
                order.append((change, approach))
                if change.approved_names and approach == COMBINED:
                    order.append((change, NEXT_RUN))
    return order


def run_all(
    order: Order,
    run_one: Callable[[ScreenChange, str], RunRecord],
    log_path: Path,
    budget: Decimal,
) -> str:
    """Do the runs and log each one at once. Return in words how it ended."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.touch(exist_ok=False)
    spent: Decimal = Decimal("0")
    was_success: bool = False
    for number, (change, approach) in enumerate(order, start=1):
        if approach == NEXT_RUN and not was_success:
            # There are no repaired steps to replay, so it would only do a first repair again.
            print(f"{number}/{len(order)} {change.name}, {approach}: left out", flush=True)
            continue
        # Twice the limit: it is checked before a call, so the last call can go over it.
        if approach != SCRIPT and spent + 2 * RUN_COST_LIMIT > budget:
            return f"stopped before run {number}: it could pass the budget of ${budget}"
        try:
            record: RunRecord = run_one(change, approach)
        except Exception as error:
            # Not the fault of the approach, so it is logged as unknown and not as a safe stop.
            record = start_record(approach, "")
            record.stop_reason = f"the run could not be prepared: {type(error).__name__}: {error}"
            record.wrong_entries = None
        was_success = record.success
        record.approach = approach
        record.screen = change.name
        append_record(log_path, record)
        spent += record.cost_dollars
        print(
            f"{number}/{len(order)} {change.name}, {approach}: {record.outcome}, "
            f"{record.seconds:.1f} s, {record.model_calls} calls, ${spent} so far",
            flush=True,
        )
    return f"all {len(order)} runs done"


def tell_about_names(start_planner: StartPlanner, change: ScreenChange) -> StartPlanner:
    """Return a way to start the model that also tells it what a person has approved, if it may."""

    def start_told(task: str) -> Planner:
        if change.is_model_told:
            for new, old in change.approved_names.items():
                task += f"\nA person has checked that the box '{new}' is the renamed box '{old}'."
        return start_planner(task)

    return start_told


def set_box_label(layout_path: Path, label: str) -> None:
    """Give the box for the shipment number this label in GnuCash's own layout file."""
    layout: str = layout_path.read_text(encoding="utf-8")
    current: str = NEW_LABEL if f">{NEW_LABEL}<" in layout else OLD_LABEL
    found: int = layout.count(f">{current}<")
    # Once in the window for a new bill and once in the opened bill.
    if found != 2:
        raise ValueError(f"expected the label '{current}' 2 times in {layout_path}, found {found}")
    layout_path.write_text(layout.replace(f">{current}<", f">{label}<"), encoding="utf-8")


def prepare_screen(change: ScreenChange) -> Screen:
    """Open GnuCash on a fresh book, with this change of the screen."""
    # Imported here because it works only in the container, and the tests also run on the Mac.
    from replay_agent import desktop

    set_box_label(LAYOUT_PATH, change.box_label)
    screen: Screen = open_fresh_book()
    # The tip opens a little after the main window. Every run starts from a screen at rest.
    desktop.wait_for_window(TIP_WINDOW)
    if change.is_tip_closed:
        desktop.click(TIP_WINDOW, "push button", "Close")
        deadline: float = time.monotonic() + desktop.TIMEOUT_SECONDS
        while TIP_WINDOW in screen.open_windows():
            if time.monotonic() > deadline:
                raise TimeoutError("the tip of the day did not close")
            time.sleep(desktop.POLL_SECONDS)
    return screen


class RealRuns:
    """Does single runs in the real GnuCash, with the given ways to start a model."""

    def __init__(
        self, invoice: Invoice, start_agent: StartPlanner, start_repair: StartPlanner, folder: Path
    ) -> None:
        """Remember what the runs share. The saved steps are kept in `folder`."""
        self._invoice = invoice
        self._start_agent = start_agent
        self._start_repair = start_repair
        self._store_path = folder / "steps.db"

    def run_one(self, change: ScreenChange, approach: str) -> RunRecord:
        """Prepare the screen, do one run and return its record."""
        from replay_agent.fixed_script import operate_gnucash

        screen: Screen = prepare_screen(change)
        if approach == SCRIPT:
            return run_script(self._invoice, BOOK_PATH, screen, operate_gnucash)
        if approach == AGENT:
            return run_agent(
                self._invoice,
                BOOK_PATH,
                tell_about_names(self._start_agent, change)(describe_task(self._invoice)),
                screen,
                AGENT_LIMITS,
                change.approved_names,
            )
        name: str = store_name(self._invoice)
        if approach == COMBINED:
            # Back to the steps as they were learned, so that every repair starts from the same.
            lines: list[str] = STEPS_PATH.read_text(encoding="utf-8").splitlines()
            save_steps(self._store_path, name, [Step.model_validate_json(line) for line in lines])
        record: RunRecord = run_replay(
            self._invoice,
            BOOK_PATH,
            self._store_path,
            screen,
            start_planner=tell_about_names(self._start_repair, change),
            limits=REPAIR_LIMITS,
            approved_names=change.approved_names,
        )
        keep_repairs(name, record, self._store_path)
        return record


def main() -> int:
    """Do the whole experiment with the real model."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, required=True, help="how many of each kind")
    parser.add_argument("--budget", type=Decimal, required=True, help="dollars, never passed")
    parser.add_argument("--log", type=Path, required=True, help="a new file")
    options: argparse.Namespace = parser.parse_args()
    invoice: Invoice = next(
        invoice
        for invoice in load_invoices(Path("samples/invoices.json"))
        if invoice.invoice_number == "INV-205"
    )
    api_key, model = read_model_settings()
    with tempfile.TemporaryDirectory() as folder:
        runs: RealRuns = RealRuns(
            invoice,
            make_start_planner(api_key, model, INSTRUCTIONS, TOOL_DEFINITIONS),
            make_start_planner(api_key, model, REPAIR_INSTRUCTIONS, REPAIR_TOOL_DEFINITIONS),
            Path(folder),
        )
        try:
            print(run_all(make_order(options.runs), runs.run_one, options.log, options.budget))
        finally:
            set_box_label(LAYOUT_PATH, OLD_LABEL)
            subprocess.run(["open-fresh-book"], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
