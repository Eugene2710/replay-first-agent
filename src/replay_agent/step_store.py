"""Keep the steps of the newest verified run in a small SQLite database."""

import sqlite3
from contextlib import closing
from pathlib import Path

from replay_agent.steps import Step

# Steps are kept per number of invoice lines, because each line needs its own steps.
CREATE_TABLE: str = """
CREATE TABLE IF NOT EXISTS steps (
    line_count INTEGER NOT NULL,
    position INTEGER NOT NULL,
    step TEXT NOT NULL,
    PRIMARY KEY (line_count, position)
)
"""


def save_steps(store_path: Path, line_count: int, steps: list[Step]) -> None:
    """Replace the steps for invoices with this many lines."""
    store_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(store_path)) as connection:
        connection.execute(CREATE_TABLE)
        # One transaction: after an error the older steps are still there, and never half of each.
        with connection:
            connection.execute("DELETE FROM steps WHERE line_count = ?", (line_count,))
            connection.executemany(
                "INSERT INTO steps VALUES (?, ?, ?)",
                (
                    (line_count, position, step.model_dump_json())
                    for position, step in enumerate(steps)
                ),
            )


def load_steps(store_path: Path, line_count: int) -> list[Step]:
    """Return the steps for invoices with this many lines, or an empty list if there are none."""
    if not store_path.exists():
        return []
    with closing(sqlite3.connect(store_path)) as connection:
        rows: list[tuple[str]] = connection.execute(
            "SELECT step FROM steps WHERE line_count = ? ORDER BY position", (line_count,)
        ).fetchall()
    return [Step.model_validate_json(row[0]) for row in rows]
