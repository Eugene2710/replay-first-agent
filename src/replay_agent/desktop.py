"""Operate GnuCash through AT-SPI, the Linux accessibility interface.

Works only inside the container. Three rules keep a wrong entry from going unnoticed:
look a control up again before every use, use it only if exactly one matches, and read
every box back after typing. Anything else raises DesktopError.
"""

import subprocess
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pyatspi
from gi.repository import GLib

# The accessibility library has no type hints, so its controls cannot be described more exactly.
type AccessibleControl = Any

TIMEOUT_SECONDS: float = 10
POLL_SECONDS: float = 0.1
# A box starts 6 pixels after its label. A box further away belongs to another label.
LARGEST_GAP_PIXELS: int = 20
# Far enough past the label to be inside the box, and not on its border.
HIDDEN_BOX_OFFSET_PIXELS: int = 30


# The controls worth describing in words. The others only hold or decorate them.
DESCRIBED_ROLES: frozenset[str] = frozenset(
    {"label", "push button", "radio button", "check box", "combo box", "menu", "status bar"}
)


class DesktopError(Exception):
    """The screen is not as expected, so the run must stop instead of guessing."""


@dataclass(frozen=True)
class Element:
    """A control and the place where it was when it was found."""

    control: AccessibleControl
    left: int
    top: int
    width: int
    height: int


def click(window_title: str, role: str, name: str) -> None:
    """Click the one control with this role and exact name."""

    def search() -> list[AccessibleControl]:
        return [
            control
            for control in _controls_in_window(window_title)
            if control.getRoleName() == role
            and control.name == name
            and _has_state(control, pyatspi.STATE_SENSITIVE)
            # The items of a closed menu are not on the screen, but can still be clicked.
            and (role == "menu item" or _has_state(control, pyatspi.STATE_SHOWING))
        ]

    description: str = f"{role} '{name}' in window '{window_title}'"
    control: AccessibleControl = _wait_for_one(search, description)
    if not control.queryAction().doAction(0):
        raise DesktopError(f"clicking {description} was refused")


def choose_menu_item(window_title: str, menu: str, item: str) -> None:
    """Open a menu and choose an item with real mouse clicks.

    Needed for items that open a question, such as Post Bill. With click(), GnuCash does not
    finish answering until the question is closed, and this program can see no windows meanwhile.
    """
    for role, name in (("menu", menu), ("menu item", item)):
        element: Element = _find_visible(window_title, role, name)
        _click_with_mouse(element.left + element.width // 2, element.top + element.height // 2)


def find_box(window_title: str, label: str) -> Element:
    """Return the text box directly to the right of a label."""

    def search() -> list[Element]:
        elements: list[Element] = _visible_elements(window_title)
        return [
            box
            for label_element in elements
            if _is_label(label_element, label)
            for box in elements
            if box.control.getRoleName() == "text" and _is_beside(label_element, box)
        ]

    return _wait_for_one(search, f"box beside label '{label}' in window '{window_title}'")


def read_box(window_title: str, label: str) -> str:
    """Return the text in the box beside a label."""
    return _text_of(find_box(window_title, label).control)


def fill_box(window_title: str, label: str, text: str) -> None:
    """Replace the text in the box beside a label, then read it back."""
    _set_text(find_box(window_title, label), text)
    _expect_text(window_title, label, text)


def choose_suggestion(window_title: str, label: str, text: str) -> None:
    """Pick an entry from the list GnuCash suggests while typing, then read it back."""
    _set_text(find_box(window_title, label), "")
    # Leave out the last character. The full text can then only come from a picked suggestion,
    # so reading it back proves that GnuCash knows the entry, and not just that we typed it.
    type_text(text[:-1])
    # Without a suggestion list, Return would press OK and save an unfinished bill.
    _wait_until(_is_suggestion_list_open, f"no suggestion appeared for '{text}'")
    press_key("Down")
    press_key("Return")
    _expect_text(window_title, label, text)
    # GnuCash uses the entry, and moves the form, only after the box is left.
    press_key("Tab")
    _expect_text(window_title, label, text)


def fill_hidden_box(window_title: str, label: str, text: str) -> None:
    """Fill a box that the accessibility interface does not show, then read it back."""
    _click_hidden_box(window_title, label)
    press_key("ctrl+a")
    type_text(text)
    # GnuCash checks and may change the text only after the box is left.
    press_key("Tab")
    saved: str = read_hidden_box(window_title, label)
    if saved != text:
        raise DesktopError(f"box beside '{label}' holds '{saved}', expected '{text}'")


def read_hidden_box(window_title: str, label: str) -> str:
    """Return the text of a box that the accessibility interface does not show, by copying it."""
    # Empty the clipboard first, so that text copied earlier can never pass as this box's text.
    _run("xclip", "-selection", "clipboard", "-in")
    _click_hidden_box(window_title, label)
    press_key("ctrl+a")
    press_key("ctrl+c")

    def has_copied() -> bool:
        return _read_clipboard() != ""

    _wait_until(has_copied, f"nothing could be copied from the box beside '{label}'")
    return _read_clipboard()


def wait_for_amount(window_title: str, label: str, expected: str) -> None:
    """Wait until the text just to the right of a label, such as 'Total:', is as expected."""

    # The amount changes a moment after a line is entered, so keep reading until the deadline.
    deadline: float = time.monotonic() + TIMEOUT_SECONDS
    shown: list[str] = []
    while time.monotonic() < deadline:
        try:
            shown = _amounts_beside(window_title, label)
        except GLib.GError:
            # A control can vanish while the window is being redrawn. Read again.
            pass
        if shown == [expected]:
            return
        time.sleep(POLL_SECONDS)
    raise DesktopError(f"'{label}' shows '{', '.join(shown)}', expected '{expected}'")


def read_amount(window_title: str, label: str) -> str:
    """Return the text just to the right of a label, such as 'Total:'."""

    def search() -> list[str]:
        return _amounts_beside(window_title, label)

    return _wait_for_one(search, f"amount beside '{label}' in window '{window_title}'")


def read_window_titles() -> list[str]:
    """Return the title of every window on the screen, apart from pop-up lists."""

    def read() -> list[str]:
        return [window.name for window in _visible_windows() if not _is_popup_list(window)]

    return _read_steadily(read)


def read_status_bar(window_title: str) -> str:
    """Return the text of the status bar as it is now."""

    def read() -> str:
        return " ".join(
            element.control.name.strip()
            for element in _visible_elements(window_title)
            if element.control.getRoleName() == "status bar"
        )

    return _read_steadily(read)


def describe_window(window_title: str) -> str:
    """List the controls in a window as text, with the label that belongs to each box."""

    def read() -> str:
        return _describe_window(window_title)

    return _read_steadily(read)


def _describe_window(window_title: str) -> str:
    """Do the work of describe_window once, without trying again."""
    elements: list[Element] = _visible_elements(window_title)
    lines: list[str] = []
    for element in elements:
        role: str = element.control.getRoleName()
        name: str = element.control.name.strip("\u2066\u2069 ")
        if role == "text":
            labels: list[str] = [
                other.control.name
                for other in elements
                if other.control.getRoleName() == "label" and _is_beside(other, element)
            ]
            label: str = f" beside '{labels[0]}'" if labels else ""
            lines.append(f"box{label} contains '{_text_of(element.control)}'")
        elif name and role in DESCRIBED_ROLES:
            greyed: bool = not _has_state(element.control, pyatspi.STATE_SENSITIVE)
            lines.append(f"{role} '{name}'{' (greyed out)' if greyed else ''}")
    return "\n".join(lines)


def wait_for_window(window_title: str) -> None:
    """Wait until exactly one window has this text in its title."""

    def search() -> list[AccessibleControl]:
        return [window for window in _visible_windows() if window_title in window.name]

    _wait_for_one(search, f"window '{window_title}'")


def has_unsaved_changes() -> bool:
    """Tell whether GnuCash shows a star in front of the file name in its title."""
    return any(title.startswith("*") for title in read_window_titles())


def wait_until_saved() -> None:
    """Wait until GnuCash no longer marks the book as changed."""

    def is_saved() -> bool:
        # With no window at all there is no star either, and that must not count as saved.
        return len(_visible_windows()) > 0 and not has_unsaved_changes()

    _wait_until(is_saved, "GnuCash still shows unsaved changes")


def wait_for_status_bar(window_title: str, expected: str) -> None:
    """Wait until the status bar shows this text, which tells which grid column is active."""

    def read() -> list[str]:
        return [
            element.control.name.strip()
            for element in _visible_elements(window_title)
            if element.control.getRoleName() == "status bar"
        ]

    def shows_expected() -> bool:
        return read() == [expected]

    _wait_until(shows_expected, f"the status bar does not show '{expected}'")


def type_text(text: str) -> None:
    """Type wherever the focus is. Check where that is first: nothing is read back."""
    _run("xdotool", "type", text)


def press_key(key: str) -> None:
    """Press one key or combination, such as 'Tab' or 'ctrl+a', wherever the focus is."""
    _run("xdotool", "key", key)


def _wait_for_one[Found](search: Callable[[], list[Found]], description: str) -> Found:
    """Repeat a search until it finds exactly one match, and raise if it never does."""
    deadline: float = time.monotonic() + TIMEOUT_SECONDS
    while True:
        found: list[Found] = []
        try:
            found = search()
        except GLib.GError:
            # A control can vanish while a window opens or closes. Search again.
            pass
        if len(found) == 1:
            return found[0]
        if time.monotonic() > deadline:
            raise DesktopError(f"expected exactly 1 {description}, found {len(found)}")
        time.sleep(POLL_SECONDS)


def _read_steadily[Value](read: Callable[[], Value]) -> Value:
    """Read something from the screen, trying again if a control vanishes meanwhile."""

    def search() -> list[Value]:
        return [read()]

    return _wait_for_one(search, "steady screen")


def _wait_until(is_ready: Callable[[], bool], problem: str) -> None:
    """Repeat a check until it is true, and raise the problem if it never is."""
    deadline: float = time.monotonic() + TIMEOUT_SECONDS
    while True:
        try:
            if is_ready():
                return
        except GLib.GError:
            # A control can vanish while a window opens or closes. Check again.
            pass
        if time.monotonic() > deadline:
            raise DesktopError(problem)
        time.sleep(POLL_SECONDS)


def _expect_text(window_title: str, label: str, expected: str) -> None:
    """Wait until the box beside a label holds this text, looking the box up every time."""

    def holds_expected() -> bool:
        return read_box(window_title, label) == expected

    _wait_until(holds_expected, f"box beside '{label}' does not hold '{expected}'")


def _set_text(box: Element, text: str) -> None:
    """Put the focus in a box and replace its text."""
    box.control.queryComponent().grabFocus()
    box.control.queryEditableText().setTextContents(text)


def _text_of(control: AccessibleControl) -> str:
    """Return all the text in a control."""
    return str(control.queryText().getText(0, -1))


def _click_hidden_box(window_title: str, label: str) -> None:
    """Click with the mouse just to the right of a label, looking the label up first."""

    found: Element = _find_visible(window_title, "label", label)
    _click_with_mouse(
        found.left + found.width + HIDDEN_BOX_OFFSET_PIXELS, found.top + found.height // 2
    )

    def no_visible_box_has_focus() -> bool:
        return not any(
            element.control.getRoleName() == "text"
            and _has_state(element.control, pyatspi.STATE_FOCUSED)
            for element in _visible_elements(window_title)
        )

    # If a box we can see still has the focus, the click missed and typing would overwrite it.
    _wait_until(no_visible_box_has_focus, f"clicking the box beside '{label}' missed it")


def _find_visible(window_title: str, role: str, name: str) -> Element:
    """Return the one visible control with this role and exact name, and where it is now."""

    def search() -> list[Element]:
        return [
            element
            for element in _visible_elements(window_title)
            if element.control.getRoleName() == role and element.control.name == name
        ]

    return _wait_for_one(search, f"visible {role} '{name}' in window '{window_title}'")


def _click_with_mouse(column: int, row: int) -> None:
    """Move the mouse to a place on the screen and click."""
    _run("xdotool", "mousemove", str(column), str(row), "click", "1")


def _is_suggestion_list_open() -> bool:
    """Tell whether a pop-up list is open."""
    return any(_is_popup_list(window) for window in _visible_windows())


def _is_popup_list(window: AccessibleControl) -> bool:
    """Tell a pop-up list, which has no title, from a message without one by its role."""
    return bool(window.getRoleName() == "window" and window.name == "")


def _amounts_beside(window_title: str, label: str) -> list[str]:
    """Return the texts that start just to the right of a label."""
    elements: list[Element] = _visible_elements(window_title)
    return [
        # GnuCash puts invisible text direction marks around amounts.
        value.control.name.strip("\u2066\u2069")
        for label_element in elements
        if _is_label(label_element, label)
        for value in elements
        if value.control.getRoleName() == "label" and _is_beside(label_element, value)
    ]


def _is_label(element: Element, text: str) -> bool:
    """Tell whether an element is the label with this exact text."""
    return bool(element.control.getRoleName() == "label" and element.control.name == text)


def _is_beside(label: Element, box: Element) -> bool:
    """Tell whether a box is on the same row as a label, and starts just after it."""
    # GnuCash does not link labels to boxes, so their positions are the only connection.
    label_middle: int = label.top + label.height // 2
    gap: int = box.left - (label.left + label.width)
    return box.top <= label_middle <= box.top + box.height and 0 <= gap <= LARGEST_GAP_PIXELS


def _visible_elements(window_title: str) -> list[Element]:
    """Return every visible control in a window, with its position at this moment."""
    elements: list[Element] = []
    for control in _controls_in_window(window_title):
        if _has_state(control, pyatspi.STATE_SHOWING):
            component = control.queryComponent()
            place = component.getExtents(pyatspi.DESKTOP_COORDS)
            elements.append(Element(control, place.x, place.y, place.width, place.height))
    return elements


def _controls_in_window(window_title: str) -> list[AccessibleControl]:
    """Return every control in the windows whose title contains this text."""
    # Part of the title, because GnuCash adds to it: 'New Bill' becomes 'New Bill - INV-203'.
    return [
        control
        for window in _visible_windows()
        if window_title in window.name
        for control in _walk(window)
    ]


def _visible_windows() -> list[AccessibleControl]:
    """Return every window that is on the screen."""
    return [
        window
        for application in pyatspi.Registry.getDesktop(0)
        if application is not None
        for window in application
        if window is not None and _has_state(window, pyatspi.STATE_SHOWING)
    ]


def _walk(control: AccessibleControl) -> Iterator[AccessibleControl]:
    """Go through a control and everything inside it."""
    yield control
    for child in control:
        # A control that disappears while the list is read leaves None behind.
        if child is not None:
            yield from _walk(child)


def _has_state(control: AccessibleControl, state: object) -> bool:
    """Tell whether a control is in a state such as 'showing'."""
    return bool(control.getState().contains(state))


def _read_clipboard() -> str:
    """Return the copied text, or empty text when there is none."""
    # xclip fails when the clipboard is empty, which is a normal answer here.
    return subprocess.run(
        ["xclip", "-selection", "clipboard", "-out"], capture_output=True, text=True
    ).stdout


def _run(*command: str) -> None:
    """Run a small program with no input, and raise if it fails."""
    # xclip stays in the background to serve the clipboard, so waiting for its output would hang.
    subprocess.run(
        command,
        check=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
