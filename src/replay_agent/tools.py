"""The short list of actions a model can ask for, described in the way the API expects."""

from typing import Any

WINDOWS: tuple[str, ...] = ("GnuCash Tip Of The Day", "- GnuCash", "New Bill", "Question")
BUTTONS: tuple[str, ...] = ("OK", "Cancel", "Close", "Save", "No, not this time")
MENU_ITEMS: tuple[str, ...] = ("New Bill…", "Post Bill")
KEYS: tuple[str, ...] = ("Tab", "shift+Tab", "Return", "Escape")


class ToolError(Exception):
    """An action was blocked or failed. The model is told why and may try something else."""


def _choice(description: str, options: tuple[str, ...]) -> dict[str, Any]:
    """Describe a text argument that must be one of these options."""
    return {"type": "string", "description": description, "enum": list(options)}


def _text(description: str) -> dict[str, Any]:
    """Describe a text argument."""
    return {"type": "string", "description": description}


def _tool(name: str, description: str, **arguments: dict[str, Any]) -> dict[str, Any]:
    """Describe one action. Every argument is required."""
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": arguments,
            "required": list(arguments),
            "additionalProperties": False,
        },
    }


WINDOW: dict[str, Any] = _choice(
    "Part of the window's title. '- GnuCash' is the main window, which also shows an opened bill.",
    WINDOWS,
)
LABEL: dict[str, Any] = _text("The label to the left of the box, exactly as shown")

TOOL_DEFINITIONS: Any = [
    _tool(
        "look",
        "List the visible controls in a window: buttons, labels, boxes and what they contain. "
        "Date boxes and the cells of the line-item grid cannot be listed.",
        window=WINDOW,
    ),
    _tool("click", "Click a button.", window=WINDOW, button=_choice("The button's name", BUTTONS)),
    _tool(
        "choose_menu_item",
        "Choose an item from the main window's menus. The menu does not have to be open.",
        item=_choice("The item's name", MENU_ITEMS),
    ),
    _tool(
        "fill_box",
        "Replace the text in the box beside a label, and check that it was accepted.",
        window=WINDOW,
        label=LABEL,
        text=_text("The text, exactly as on the invoice"),
    ),
    _tool(
        "fill_date",
        "Fill the date box beside a label, and check that it was accepted.",
        window=WINDOW,
        label=LABEL,
        date=_text("The date, such as 2026-01-31"),
    ),
    _tool(
        "choose_suggestion",
        "Fill a box that looks up an existing record, such as a vendor, and pick the match.",
        window=WINDOW,
        label=LABEL,
        text=_text("The record's full name"),
    ),
    _tool(
        "press_key",
        "Press a key in the line-item grid. The answer is the status bar text, which tells "
        "which column is now active. Tab moves to the next column, shift+Tab to the previous one. "
        "Return finishes a line.",
        key=_choice("The key", KEYS),
    ),
    _tool(
        "type_text",
        "Type into the active column of the line-item grid. Nothing is typed unless the "
        "status bar shows the text you expect.",
        column=_text("The status bar text of the column, exactly as press_key returned it"),
        text=_text("The text, exactly as on the invoice"),
    ),
    _tool("finish", "Say that the bill is entered, posted and saved."),
    _tool(
        "give_up",
        "Stop because the bill cannot be entered safely. A person will take over.",
        reason=_text("What went wrong"),
    ),
]

# The same actions, but during a repair finish means one step and not the whole bill.
REPAIR_TOOL_DEFINITIONS: Any = [
    (
        _tool("finish", "Say that the step is done and the screen to reach is showing.")
        if definition["name"] == "finish"
        else definition
    )
    for definition in TOOL_DEFINITIONS
]
