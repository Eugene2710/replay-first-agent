"""What the model is told about GnuCash: the instructions and the short list of actions."""

from typing import Any

from replay_agent.tools import choice_argument, define_tool, for_repair, text_argument

WINDOWS: tuple[str, ...] = ("GnuCash Tip Of The Day", "- GnuCash", "New Bill", "Question")
BUTTONS: tuple[str, ...] = ("OK", "Cancel", "Close", "Save", "No, not this time")
MENU_ITEMS: tuple[str, ...] = ("New Bill…", "Post Bill")
KEYS: tuple[str, ...] = ("Tab", "shift+Tab", "Return", "Escape")

WINDOW: dict[str, Any] = choice_argument(
    "Part of the window's title. '- GnuCash' is the main window, which also shows an opened bill.",
    WINDOWS,
)
LABEL: dict[str, Any] = text_argument("The label to the left of the box, exactly as shown")

TOOL_DEFINITIONS: Any = [
    define_tool(
        "look",
        "List the visible controls in a window: buttons, labels, boxes and what they contain. "
        "Date boxes and the cells of the line-item grid cannot be listed.",
        window=WINDOW,
    ),
    define_tool(
        "click",
        "Click a button.",
        window=WINDOW,
        button=choice_argument("The button's name", BUTTONS),
    ),
    define_tool(
        "choose_menu_item",
        "Choose an item from the main window's menus. The menu does not have to be open.",
        item=choice_argument("The item's name", MENU_ITEMS),
    ),
    define_tool(
        "fill_box",
        "Replace the text in the box beside a label, and check that it was accepted.",
        window=WINDOW,
        label=LABEL,
        text=text_argument("The text, exactly as on the invoice"),
    ),
    define_tool(
        "fill_date",
        "Fill the date box beside a label, and check that it was accepted.",
        window=WINDOW,
        label=LABEL,
        date=text_argument("The date, such as 2026-01-31"),
    ),
    define_tool(
        "choose_suggestion",
        "Fill a box that looks up an existing record, such as a vendor, and pick the match.",
        window=WINDOW,
        label=LABEL,
        text=text_argument("The record's full name"),
    ),
    define_tool(
        "press_key",
        "Press a key in the line-item grid. The answer is the status bar text, which tells "
        "which column is now active. Tab moves to the next column, shift+Tab to the previous one. "
        "Return finishes a line.",
        key=choice_argument("The key", KEYS),
    ),
    define_tool(
        "type_text",
        "Type into the active column of the line-item grid. Nothing is typed unless the "
        "status bar shows the text you expect.",
        column=text_argument("The status bar text of the column, exactly as press_key returned it"),
        text=text_argument("The text, exactly as on the invoice"),
    ),
    define_tool("finish", "Say that the bill is entered, posted and saved."),
    define_tool(
        "give_up",
        "Stop because the bill cannot be entered safely. A person will take over.",
        reason=text_argument("What went wrong"),
    ),
]

REPAIR_TOOL_DEFINITIONS: Any = for_repair(TOOL_DEFINITIONS)

GNUCASH_FACTS: str = """What to know about GnuCash:
- In the New Bill window, the invoice number is the Bill ID and the shipment number is the \
Billing ID.
- After the New Bill window is confirmed, the bill opens in the main window with its grid ready \
for the first line. The columns are, in order: Description, Action, Expense Account, Quantity, \
Unit Price. For every line, press Tab to reach Description, type its value, and only then press \
Tab again. Leave Action empty. Press Return after the Unit Price to finish the line.
- Check the New Bill window before confirming it. Its values cannot be changed afterwards, and \
only one bill can be started.
- Keys work only while the bill is the only open window.
- Posting opens a window titled Question. Confirm it with its OK button.
- A star at the start of the main window's title means there are unsaved changes."""

INSTRUCTIONS: str = f"""You enter carrier invoices as vendor bills in GnuCash, a desktop \
accounting application, by calling tools that operate its screen.

The work: close the tip of the day if it is open, create a new bill and fill in its window, \
confirm it, type every invoice line into the grid, post the bill on the invoice date, and save.

{GNUCASH_FACTS}

Use the exact values from the invoice. If an action fails, look at the window before trying \
again. If the bill cannot be entered correctly, give up and say why: stopping is better than a \
wrong entry. Call finish once the bill is posted and saved."""

REPAIR_INSTRUCTIONS: str = f"""You repair one step of a saved workflow that enters a vendor \
bill in GnuCash, a desktop accounting application, by calling tools that operate its screen.

The saved steps are repeated by a program. One of them no longer fits the screen, for example \
because a control has another name or a window is open that was not there before. Do only that \
step. The program did the steps before it, and does the steps after it.

{GNUCASH_FACTS}

Look at the window first if you do not know what a control is called now. Use the exact value \
from the step. The step may have been done already, or may no longer be needed. Call finish as \
soon as the step is done and the screen to reach is showing. If that is not possible, give up \
and say why: stopping is better than a wrong entry."""
