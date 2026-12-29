"""Keep one record for every run, so that the approaches can be compared later."""

from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel


class RunRecord(BaseModel):
    """What one run did, how long it took and what it cost."""

    approach: str
    # How the experiment had changed the screen. Every other run uses GnuCash as it is.
    screen: str = "unchanged"
    invoice_number: str
    model: str
    started_at: str
    # Disputed means that the invoice is wrong. This is the only place where that is noted: a
    # person decides what to tell the carrier. A success is always "entered".
    outcome: Literal["entered", "disputed", "stopped"] = "stopped"
    success: bool = False
    stop_reason: str = ""
    # What was wanted is saved, and right. Without success, the run stopped only after saving it.
    is_result_saved: bool = False
    seconds: float = 0
    rate_limit_seconds: float = 0
    model_calls: int = 0
    input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0
    cost_dollars: Decimal = Decimal("0")
    # None means unknown, because the screen or the book could not be read.
    wrong_entries: int | None = 0
    # Every action with its answer, to see afterwards why a run went wrong.
    actions: list[dict[str, Any]] = []


def append_record(log_path: Path, record: RunRecord) -> None:
    """Add a run to the log as one line of JSON."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as log_file:
        log_file.write(record.model_dump_json() + "\n")


def load_records(log_path: Path) -> list[RunRecord]:
    """Return every run in the log, in the order in which they were made."""
    lines: list[str] = log_path.read_text(encoding="utf-8").splitlines()
    return [RunRecord.model_validate_json(line) for line in lines]
