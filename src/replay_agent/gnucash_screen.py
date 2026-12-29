"""Carry out the model's actions in GnuCash. Works only inside the container."""

import time
from collections.abc import Callable
from typing import Any

from replay_agent import desktop
from replay_agent.gnucash_safety import MAIN_WINDOW, POST_WINDOW
from replay_agent.planner import ToolCall
from replay_agent.steps import ScreenState
from replay_agent.tools import ToolError

# A click can open or close a window. Give it a moment, so that the model's answer shows the result.
# A saved step needs no pause: the replay waits for the screen that the step should lead to.
SETTLE_SECONDS: float = 0.5


class GnuCashScreen:
    """Runs actions that the safety check has allowed, and answers its questions."""

    def __init__(self) -> None:
        """Wait until GnuCash is open."""
        desktop.wait_for_window(MAIN_WINDOW)

    def run(self, call: ToolCall) -> str:
        """Do one action. A screen that is not as expected becomes an answer for the model."""
        try:
            return self._run(call.name, call.input, 0 if call.is_saved else SETTLE_SECONDS)
        except desktop.DesktopError as error:
            raise ToolError(str(error)) from error

    def _run(self, name: str, arguments: dict[str, Any], pause: float) -> str:
        """Pass an action on to the desktop adapter, and pause before describing the result."""
        window: str = arguments.get("window", "")
        if name == "look":
            return self._windows() + desktop.describe_window(window)
        if name == "click":
            desktop.click(window, "push button", arguments["button"])
        elif name == "choose_menu_item" and arguments["item"] == "Post Bill":
            desktop.choose_menu_item(MAIN_WINDOW, "Edit", "Post Bill")
        elif name == "choose_menu_item":
            desktop.click(MAIN_WINDOW, "menu item", arguments["item"])
        elif name == "fill_box":
            desktop.fill_box(window, arguments["label"], arguments["text"])
        elif name == "fill_date":
            desktop.fill_hidden_box(window, arguments["label"], arguments["date"])
        elif name == "choose_suggestion":
            desktop.choose_suggestion(window, arguments["label"], arguments["text"])
        elif name == "press_key":
            desktop.press_key(arguments["key"])
            time.sleep(pause)
            return f"status bar: {desktop.read_status_bar(MAIN_WINDOW)}"
        elif name == "type_text":
            desktop.wait_for_status_bar(MAIN_WINDOW, arguments["column"])
            desktop.type_text(arguments["text"])
        else:
            raise ToolError(f"nothing is known about '{name}'")
        time.sleep(pause)
        return f"done\n{self._windows()}"

    def _windows(self) -> str:
        """Return the titles of the open windows, the simplest sign of what just happened."""
        return f"open windows: {self.open_windows()}\n"

    def read_state(self) -> ScreenState:
        """Return the window titles and the status bar, for a later replay to compare."""
        return ScreenState(
            windows=self.open_windows(),
            status_bar=self._ask(desktop.read_status_bar, MAIN_WINDOW),
        )

    def total(self) -> str:
        """Return the total shown on the bill."""
        return self._ask(desktop.read_amount, MAIN_WINDOW, "Total:")

    def payable_account(self) -> str:
        """Return the account in the posting window."""
        return self._ask(desktop.read_box, POST_WINDOW, "Post to Account")

    def posting_date(self) -> str:
        """Return the date in the posting window."""
        return self._ask(desktop.read_hidden_box, POST_WINDOW, "Post Date")

    def open_windows(self) -> list[str]:
        """Return the titles of the open windows."""
        return self._ask(desktop.read_window_titles)

    def is_posted(self, invoice_number: str) -> bool:
        """Tell whether the bill is open and posted. GnuCash then calls it 'View Bill'."""
        return any(f"View Bill - {invoice_number} " in title for title in self.open_windows())

    def has_unsaved_changes(self) -> bool:
        """Tell whether GnuCash has changes that are not in the file."""
        return self._ask(desktop.has_unsaved_changes)

    def _ask[Value](self, read: Callable[..., Value], *arguments: str) -> Value:
        """Read a value, and report a value that is not there as a failed action."""
        try:
            return read(*arguments)
        except desktop.DesktopError as error:
            raise ToolError(str(error)) from error
