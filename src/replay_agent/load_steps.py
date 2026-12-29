"""Load the ready-made steps, so that a fresh clone can replay without a model or a key.

Run inside the container: python -m replay_agent.load_steps
It replaces the steps in runs/steps.db, and so also undoes a repair.
"""

from pathlib import Path

from replay_agent.carrier_rules import STORE_NAME
from replay_agent.enter_bill import STORE_PATH
from replay_agent.step_store import save_steps
from replay_agent.steps import Step

DATA_PATH: Path = Path("tests/data")
# Saved by verified runs of Claude Haiku 5.5 on INV-203, which has two lines.
READY_STEPS: dict[str, str] = {
    STORE_NAME: "website-steps-from-inv-203.jsonl",
    "GnuCash bill with 2 lines": "steps-from-inv-203.jsonl",
}


def load_ready_steps(data_path: Path, store_path: Path) -> list[str]:
    """Replace the saved steps by the ready-made ones. Return in words what was loaded."""
    messages: list[str] = []
    for name, file_name in READY_STEPS.items():
        lines: list[str] = (data_path / file_name).read_text(encoding="utf-8").splitlines()
        steps: list[Step] = [Step.model_validate_json(line) for line in lines]
        save_steps(store_path, name, steps)
        messages.append(f"{len(steps)} steps loaded for '{name}'")
    return messages


if __name__ == "__main__":
    print("\n".join(load_ready_steps(DATA_PATH, STORE_PATH)))
