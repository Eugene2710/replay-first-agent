"""Check that the ready-made steps can be loaded into a store that does not exist yet."""

from pathlib import Path

from replay_agent.carrier_rules import STORE_NAME
from replay_agent.gnucash_steps import store_name
from replay_agent.invoice import Invoice, load_invoices
from replay_agent.load_steps import load_ready_steps
from replay_agent.step_store import load_steps, save_steps
from replay_agent.steps import Step

PROJECT_PATH: Path = Path(__file__).parent.parent
DATA_PATH: Path = PROJECT_PATH / "tests/data"


def names_a_replay_looks_for() -> list[str]:
    """Return the names under which a replay of INV-205 looks for its steps."""
    invoices: list[Invoice] = load_invoices(PROJECT_PATH / "samples/invoices.json")
    invoice: Invoice = next(one for one in invoices if one.invoice_number == "INV-205")
    return [STORE_NAME, store_name(invoice)]


def test_a_replay_finds_the_loaded_steps(tmp_path: Path) -> None:
    """A fresh clone has no store, so a replay would find no steps."""
    store_path: Path = tmp_path / "runs" / "steps.db"
    load_ready_steps(DATA_PATH, store_path)
    website_name, bill_name = names_a_replay_looks_for()
    assert len(load_steps(store_path, website_name)) == 3
    assert len(load_steps(store_path, bill_name)) == 30


def test_loading_again_goes_back_to_the_ready_steps(tmp_path: Path) -> None:
    """After a repair on a changed website, this brings back the steps for the original one."""
    store_path: Path = tmp_path / "steps.db"
    load_ready_steps(DATA_PATH, store_path)
    website_name: str = names_a_replay_looks_for()[0]
    ready: list[Step] = load_steps(store_path, website_name)
    save_steps(store_path, website_name, ready[:1])
    load_ready_steps(DATA_PATH, store_path)
    assert load_steps(store_path, website_name) == ready
