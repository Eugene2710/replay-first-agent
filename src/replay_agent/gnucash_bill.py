"""One bill in GnuCash, in the form that the engine can work with."""

from collections.abc import Mapping
from dataclasses import replace
from types import MappingProxyType
from typing import Any, Protocol

from replay_agent import gnucash_safety, gnucash_steps
from replay_agent.invoice import Invoice
from replay_agent.planner import ToolCall
from replay_agent.run_log import RunRecord
from replay_agent.steps import VALUE_ARGUMENTS, ScreenState, Step

# Read-only, because every bill without new names shares it.
NO_NEW_NAMES: Mapping[str, str] = MappingProxyType({})


class Screen(gnucash_safety.ScreenFacts, Protocol):
    """GnuCash itself, or something that stands in for it in a test."""

    def run(self, call: ToolCall) -> str:
        """Do an action and return what the model should know. Raise ToolError if it fails."""

    def read_state(self) -> ScreenState:
        """Return what the screen shows now, so that a replay can compare it."""


class GnuCashBill:
    """Entering one invoice in GnuCash. Joins the screen with the rules for this invoice."""

    def __init__(
        self, invoice: Invoice, screen: Screen, approved_names: Mapping[str, str] = NO_NEW_NAMES
    ) -> None:
        """Remember the invoice and the screen.

        `approved_names` maps the new name of a box to the one this program knows. A person fills
        it in, never the model: code cannot tell what a box with an unknown name is for.
        """
        self._invoice = invoice
        self._screen = screen
        self._approved_names = approved_names
        self.name = gnucash_steps.store_name(invoice)
        self.values = gnucash_steps.placeholder_values(invoice)

    def run(self, call: ToolCall) -> str:
        """Do an action in GnuCash."""
        return self._screen.run(call)

    def read_state(self) -> ScreenState:
        """Return the window titles and the status bar."""
        return self._screen.read_state()

    def check_action(self, call: ToolCall) -> None:
        """Block everything that this invoice and this screen do not allow."""
        gnucash_safety.check_action(self._with_known_name(call), self._invoice, self._screen)

    def check_repair_action(self, call: ToolCall, step: Step) -> None:
        """Block the other steps of the bill."""
        gnucash_safety.check_repair_action(
            self._with_known_name(call), self._step_with_known_name(step)
        )

    def check_repair_result(self, step: Step, actions: list[dict[str, Any]]) -> None:
        """Refuse a repair that went on to another invoice line."""
        gnucash_safety.check_line_was_not_left(step, self._invoice, actions)

    def is_action_for_step(self, call: ToolCall, step: Step) -> bool:
        """Tell whether an action does what this step was saved for."""
        return gnucash_safety.is_action_for_step(
            self._with_known_name(call), self._step_with_known_name(step)
        )

    def control_to_save(self, call: ToolCall) -> dict[str, str]:
        """Return the window and the name of the control."""
        # Which keys were needed depends on where the repair started, so keys are not saved.
        if call.name == "press_key":
            return {}
        return {name: value for name, value in call.input.items() if name not in VALUE_ARGUMENTS}

    def make_steps(self, record: RunRecord) -> list[Step]:
        """Turn a verified run into steps for other invoices."""
        return gnucash_steps.make_steps(self._invoice, record)

    # The rules only ever see the known name. An approved box therefore gets exactly the checks of
    # the old one, and no rule has to be loosened. The screen still gets the name it really shows.
    def _with_known_name(self, call: ToolCall) -> ToolCall:
        """Return the action as if the box still had its old name."""
        return replace(call, input=self._translate(call.input))

    def _step_with_known_name(self, step: Step) -> Step:
        """Return the step as if the box still had its old name."""
        return step.model_copy(update={"arguments": self._translate(step.arguments)})

    def _translate(self, arguments: dict[str, Any]) -> dict[str, Any]:
        """Replace an approved new name of a box."""
        label: Any = arguments.get("label")
        # A model can send something other than text here, which the safety check then refuses.
        if not isinstance(label, str) or label not in self._approved_names:
            return arguments
        return arguments | {"label": self._approved_names[label]}
