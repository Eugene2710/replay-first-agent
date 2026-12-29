"""Check that saved steps come back unchanged and that newer steps replace older ones."""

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
    save_steps(store_path, 2, steps)
    assert load_steps(store_path, 2) == steps


def test_newer_steps_replace_all_older_ones(store_path: Path) -> None:
    """A shorter run must not leave the end of a longer one behind it."""
    save_steps(store_path, 2, [step("Tab"), step("Tab"), step("Tab")])
    save_steps(store_path, 2, [step("Return")])
    assert load_steps(store_path, 2) == [step("Return")]


def test_steps_fit_only_the_same_number_of_lines(store_path: Path) -> None:
    """Steps for two lines would leave out the third line of a longer invoice."""
    save_steps(store_path, 2, [step("Tab")])
    assert load_steps(store_path, 3) == []
    save_steps(store_path, 3, [step("Return")])
    assert load_steps(store_path, 2) == [step("Tab")]


def test_failed_save_keeps_the_older_steps(
    store_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Half a set of steps would enter half a bill."""
    save_steps(store_path, 2, [step("Tab")])

    def fail(self: Step) -> str:
        raise RuntimeError("stopped halfway")

    monkeypatch.setattr(Step, "model_dump_json", fail)
    with pytest.raises(RuntimeError):
        save_steps(store_path, 2, [step("Return")])
    monkeypatch.undo()
    assert load_steps(store_path, 2) == [step("Tab")]
