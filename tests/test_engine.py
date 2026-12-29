"""Check that the engine knows no application, and that moving code changed nothing."""

import ast
import hashlib
import json
from pathlib import Path

import pytest

from replay_agent.enter_bill import describe_task
from replay_agent.gnucash_tools import (
    BUTTONS,
    INSTRUCTIONS,
    MENU_ITEMS,
    REPAIR_INSTRUCTIONS,
    REPAIR_TOOL_DEFINITIONS,
    TOOL_DEFINITIONS,
    WINDOWS,
)
from replay_agent.invoice import load_invoices

PROJECT_PATH: Path = Path(__file__).parent.parent
SOURCE_PATH: Path = PROJECT_PATH / "src" / "replay_agent"
ENGINE: frozenset[str] = frozenset(
    {
        "agent",
        "application",
        "planner",
        "repair",
        "replay",
        "run_log",
        "safety",
        "step_store",
        "steps",
        "tools",
    }
)


def imported_modules(source: str) -> set[str]:
    """Return which modules of this project a file imports."""
    modules: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module == "replay_agent":
            modules |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            if node.module.startswith("replay_agent."):
                modules.add(node.module.removeprefix("replay_agent."))
        elif isinstance(node, ast.Import):
            modules |= {
                alias.name.removeprefix("replay_agent.")
                for alias in node.names
                if alias.name.startswith("replay_agent")
            }
    return modules


def string_values(source: str) -> set[str]:
    """Return every text in the code that is not an explanation."""
    return {
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


@pytest.mark.parametrize("name", sorted(ENGINE))
def test_engine_uses_no_application(name: str) -> None:
    """The finish check of step 9: neither its imports nor its texts name an application."""
    source: str = (SOURCE_PATH / f"{name}.py").read_text()
    assert imported_modules(source) <= ENGINE
    # Comments and docstrings may use GnuCash as an example. The code itself may not.
    tree: ast.Module = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef):
            if ast.get_docstring(node) is not None:
                node.body = node.body[1:] or [ast.Pass()]
    code: str = ast.unparse(tree)
    for word in ("gnucash", "bill", "vendor", "carrier", "website", "press_key"):
        assert word not in code.casefold(), word
    assert string_values(code).isdisjoint({*WINDOWS, *BUTTONS, *MENU_ITEMS})


def test_search_for_application_code_finds_it() -> None:
    """The check above must be able to fail, or passing would prove nothing."""
    source: str = (SOURCE_PATH / "gnucash_bill.py").read_text()
    assert not imported_modules(source) <= ENGINE


@pytest.mark.parametrize(
    ("sent", "fingerprint"),
    [
        (INSTRUCTIONS, "b9557084179fc5289264b000d4877fbd61c4de7adf14e1375005710c609c1b23"),
        (REPAIR_INSTRUCTIONS, "b162800260a1057d221186218a13668f8c92e2b3383beb38bd1ebb6102587579"),
        (TOOL_DEFINITIONS, "b27e863e3316aa14e3ba879ee1a5327bc3179d5bbc327956e7b22d970b6659a3"),
        (
            REPAIR_TOOL_DEFINITIONS,
            "b38f3f9cff4a59068f4b5928a9a260809e6cbb9cc429ec53393aa5731dde78cc",
        ),
        (
            describe_task(load_invoices(PROJECT_PATH / "samples" / "invoices.json")[0]),
            "ddd989b3625cbfd9852813e6f913caba231447bcc7e5cff988da606f5df2853d",
        ),
    ],
)
def test_model_is_told_the_same_about_gnucash_as_before(sent: object, fingerprint: str) -> None:
    """Taken before the code was moved. The paid runs of steps 5 and 8 used exactly this.

    After a wanted change, update the fingerprint and test with the real model again.
    """
    assert hashlib.sha256(json.dumps(sent).encode()).hexdigest() == fingerprint
