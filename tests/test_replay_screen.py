"""Replay steps from a real INV-203 run in the real GnuCash, for another invoice.

Run inside the container: docker compose exec desktop pytest tests/test_replay_screen.py
"""

import subprocess
from pathlib import Path

import pytest

from replay_agent import desktop
from replay_agent.enter_bill import run_replay
from replay_agent.gnucash_screen import GnuCashScreen
from replay_agent.gnucash_steps import store_name
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.run_log import RunRecord
from replay_agent.step_store import save_steps
from replay_agent.steps import Step
from replay_agent.verifier import count_records, find_bill_problems

pytestmark = pytest.mark.desktop

INVOICES: dict[str, Invoice] = {
    invoice.invoice_number: invoice for invoice in load_invoices(Path("samples/invoices.json"))
}
OTHER_INVOICE: Invoice = INVOICES["INV-205"]
BOOK_PATH: Path = Path.home() / "book" / "test-books.gnucash"
# Saved by a verified run of Claude Haiku 5.5 on INV-203 in step 6.
STEPS: list[Step] = [
    Step.model_validate_json(line)
    for line in Path("tests/data/steps-from-inv-203.jsonl").read_text().splitlines()
]


@pytest.fixture(autouse=True)
def fresh_book() -> None:
    """Start with GnuCash open on a fresh book."""
    subprocess.run(["open-fresh-book"], check=True)


def replay(steps: list[Step], store_path: Path) -> RunRecord:
    """Save the steps and replay them for the other invoice."""
    save_steps(store_path, store_name(OTHER_INVOICE), steps)
    return run_replay(OTHER_INVOICE, BOOK_PATH, store_path, GnuCashScreen())


@pytest.mark.parametrize("attempt", range(1, 6))
def test_another_invoice_is_entered_without_a_model(attempt: int, tmp_path: Path) -> None:
    """The finish check of this step, five times, each from a fresh book."""
    record: RunRecord = replay(STEPS, tmp_path / "steps.db")
    assert record.success, record.stop_reason
    assert record.model_calls == 0
    assert record.wrong_entries == 0
    # Verified again here, so that the test does not rely on the record.
    assert find_bill_problems(BOOK_PATH, OTHER_INVOICE) == []
    assert count_records(BOOK_PATH)["bill"] == 1


def test_missing_control_stops_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The saved step looks for its box in a window that is not open."""
    monkeypatch.setattr(desktop, "TIMEOUT_SECONDS", 3)
    position: int = next(
        number for number, step in enumerate(STEPS) if step.arguments.get("window") == "New Bill"
    )
    # Allowed by the safety check for another window title, so only the screen can refuse it.
    missing: Step = STEPS[position].model_copy(
        update={"arguments": STEPS[position].arguments | {"window": "Question"}}
    )
    record: RunRecord = replay(
        [*STEPS[:position], missing, *STEPS[position + 1 :]], tmp_path / "steps.db"
    )
    assert not record.success
    assert record.stop_reason.startswith(f"step {position + 1} of {len(STEPS)} (fill_box) failed")
    assert "found 0" in record.stop_reason
    assert len(record.actions) == position + 1
    assert count_records(BOOK_PATH)["bill"] == 0


def test_window_that_is_not_there_stops_before_any_action(tmp_path: Path) -> None:
    """A person already closed the tip, so the first saved screen does not match."""
    desktop.click("Tip Of The Day", "push button", "Close")
    record: RunRecord = replay(STEPS, tmp_path / "steps.db")
    assert record.stop_reason.startswith(f"step 1 of {len(STEPS)} (click) was not run")
    assert not desktop.has_unsaved_changes()
    assert count_records(BOOK_PATH)["bill"] == 0
