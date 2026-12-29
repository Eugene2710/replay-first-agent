"""Keep the steps of the newest verified run in a small SQLite database."""

import sqlite3
from contextlib import closing
from pathlib import Path

from replay_agent.steps import Step

# Not named "steps": before step 9 a table with that name had no column for the application.
CREATE_TABLE: str = """
CREATE TABLE IF NOT EXISTS application_steps (
    application TEXT NOT NULL,
    position INTEGER NOT NULL,
    step TEXT NOT NULL,
    PRIMARY KEY (application, position)
)
"""


def save_steps(store_path: Path, application: str, steps: list[Step]) -> None:
    """Replace the steps saved under this application's name."""
    store_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(store_path)) as connection:
        connection.execute(CREATE_TABLE)
        # One transaction: after an error the older steps are still there, and never half of each.
        with connection:
            connection.execute(
                "DELETE FROM application_steps WHERE application = ?", (application,)
            )
            connection.executemany(
                "INSERT INTO application_steps VALUES (?, ?, ?)",
                (
                    (application, position, step.model_dump_json())
                    for position, step in enumerate(steps)
                ),
            )


def load_steps(store_path: Path, application: str) -> list[Step]:
    """Return the steps saved under this application's name, or an empty list."""
    if not store_path.exists():
        return []
    with closing(sqlite3.connect(store_path)) as connection:
        # A store from before step 9 exists, but does not have this table yet.
        connection.execute(CREATE_TABLE)
        rows: list[tuple[str]] = connection.execute(
            "SELECT step FROM application_steps WHERE application = ? ORDER BY position",
            (application,),
        ).fetchall()
    return [Step.model_validate_json(row[0]) for row in rows]
