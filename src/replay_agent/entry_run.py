"""Run one entry of a bill in GnuCash and measure it, the same way for every approach."""

import time
from collections.abc import Callable
from pathlib import Path

from replay_agent.application import FINISHED
from replay_agent.entry_checks import (
    DisputeError,
    EntryError,
    check_may_enter,
    count_wrong_entries,
    find_entry_problems,
)
from replay_agent.gnucash_safety import ScreenFacts
from replay_agent.invoice import Invoice
from replay_agent.run_log import RunRecord
from replay_agent.verifier import count_records


def run_entry(
    record: RunRecord,
    invoice: Invoice,
    book_path: Path,
    screen: ScreenFacts,
    enter: Callable[[], str],
) -> None:
    """Check the invoice, enter it, verify the saved file and complete the record.

    `enter` operates the screen and returns why it stopped, which is FINISHED if all went well.
    """
    try:
        records_before: dict[str, int] = count_records(book_path)
        check_may_enter(invoice, book_path, screen.has_unsaved_changes())
    except EntryError as error:
        if isinstance(error, DisputeError):
            record.outcome = "disputed"
        # A refused invoice is logged like any other run, and shows that no model was called.
        record.stop_reason = f"refused: {error}"
        return
    except Exception as error:
        # The screen or the book could not be read. Nothing was entered, but the run is logged.
        record.stop_reason = f"stopped before entering: {type(error).__name__}: {error}"
        record.wrong_entries = None
        return
    start: float = time.monotonic()
    try:
        record.stop_reason = enter()
    except Exception as error:
        # Whatever went wrong, the calls made so far were paid for and something may be saved.
        record.stop_reason = f"stopped by an error: {type(error).__name__}: {error}"
    # Added, because reading the website may have taken some time before.
    record.seconds += time.monotonic() - start

    # Look at the file after every run. The model may say it is finished when it is not, and a
    # run that stopped early may still have saved something wrong.
    try:
        problems: list[str] = find_entry_problems(invoice, book_path, records_before)
        record.wrong_entries = count_wrong_entries(invoice, book_path, records_before)
    except Exception as error:
        problems = [f"the book could not be checked: {type(error).__name__}: {error}"]
        # Always reported, and never counted as a safe stop.
        record.wrong_entries = None
        record.stop_reason += f"; {problems[0]}"
    record.is_result_saved = not problems
    record.success = record.stop_reason == FINISHED and not problems
    if record.success:
        record.outcome = "entered"
    if problems and record.stop_reason == FINISHED:
        record.stop_reason = f"the saved bill is wrong: {'; '.join(problems)}"
