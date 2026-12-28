"""Check that code inside the container can see GnuCash's controls by name.

Run inside the container: docker compose exec desktop pytest tests/test_desktop.py
"""

import time
from collections.abc import Iterator
from typing import Protocol

import pytest

# The name ends in the single character "…". Three dots would find nothing.
NEW_BILL_NAME: str = "New Bill…"
TIMEOUT_SECONDS: float = 45


class Control(Protocol):
    """The parts of an accessibility control that this test uses."""

    name: str

    def getRoleName(self) -> str:
        """Return the kind of control, such as 'menu item'."""

    def __iter__(self) -> Iterator["Control | None"]:
        """Go through the controls directly inside this one."""


def count_controls(control: Control, role: str, name: str) -> int:
    """Count the controls with this role and name at or below the given control."""
    count: int = int(control.getRoleName() == role and control.name == name)
    for child in control:
        # A control can disappear while the tree is being read, which leaves None behind.
        if child is not None:
            count += count_controls(child, role, name)
    return count


@pytest.mark.desktop
def test_new_bill_menu_item_is_found_by_name() -> None:
    """GnuCash shows exactly one 'New Bill…' menu item to the accessibility interface."""
    # Imported here because these exist only on Linux, and the Mac also reads this file.
    import pyatspi
    from gi.repository import GLib

    # GnuCash needs time to open, so keep looking until the deadline.
    deadline: float = time.monotonic() + TIMEOUT_SECONDS
    found: int = 0
    while found == 0 and time.monotonic() < deadline:
        try:
            found = count_controls(pyatspi.Registry.getDesktop(0), "menu item", NEW_BILL_NAME)
        except GLib.GError:
            # While GnuCash opens, a control can vanish halfway through reading. Read again: if it
            # never settles, the deadline still fails the test.
            pass
        time.sleep(0.5)
    assert found == 1
