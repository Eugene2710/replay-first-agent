"""Check that saved steps come back unchanged and that newer steps replace older ones."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from replay_agent.step_store import load_steps, save_steps
from replay_agent.steps import ScreenState, Step


def step(key: str) -> Step:
    """Return a small step that can be told apart by its key."""
    screen: ScreenState = ScreenState(windows=["Edit Bill - {invoice_number}…"], status_bar="")
    return Step(
        intent="Move",
        action="press_key",
        arguments={"key": key},
        expect_before=screen,
        expect_after=screen,
    )


@pytest.fixture
def store_path(tmp_path: Path) -> Path:
    """Return a place for a store, in a folder that does not exist yet."""
    return tmp_path / "runs" / "steps.db"


def test_steps_come_back_in_order(store_path: Path) -> None:
    """The order matters as much as the steps."""
    steps: list[Step] = [step("Tab"), step("Return"), step("Tab")]
    save_steps(store_path, "bill", steps)
    assert load_steps(store_path, "bill") == steps


def test_newer_steps_replace_all_older_ones(store_path: Path) -> None:
    """A shorter run must not leave the end of a longer one behind it."""
    save_steps(store_path, "bill", [step("Tab"), step("Tab"), step("Tab")])
    save_steps(store_path, "bill", [step("Return")])
    assert load_steps(store_path, "bill") == [step("Return")]


def test_each_application_has_its_own_steps(store_path: Path) -> None:
    """Steps for GnuCash mean nothing on the website."""
    save_steps(store_path, "bill", [step("Tab")])
    assert load_steps(store_path, "website") == []
    save_steps(store_path, "website", [step("Return")])
    assert load_steps(store_path, "bill") == [step("Tab")]


def test_failed_save_keeps_the_older_steps(
    store_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Half a set of steps would enter half a bill."""
    save_steps(store_path, "bill", [step("Tab")])

    def fail(self: Step) -> str:
        raise RuntimeError("stopped halfway")

    monkeypatch.setattr(Step, "model_dump_json", fail)
    with pytest.raises(RuntimeError):
        save_steps(store_path, "bill", [step("Return")])
    monkeypatch.undo()
    assert load_steps(store_path, "bill") == [step("Tab")]


def test_store_from_before_step_9_is_empty_and_not_an_error(store_path: Path) -> None:
    """Its table has no application, so its steps cannot be used, and they are not removed."""
    store_path.parent.mkdir()
    with closing(sqlite3.connect(store_path)) as connection:
        connection.execute("CREATE TABLE steps (line_count INTEGER, position INTEGER, step TEXT)")
    assert load_steps(store_path, "bill") == []
    save_steps(store_path, "bill", [step("Tab")])
    assert load_steps(store_path, "bill") == [step("Tab")]
