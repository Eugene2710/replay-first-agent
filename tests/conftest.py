"""Leave the desktop tests out on computers that cannot load the Linux accessibility library."""

import sys

# A failed import inside the container must stay an error there, so this checks only the system.
DESKTOP_TESTS: list[str] = [
    "test_browser.py",
    "test_desktop.py",
    "test_experiment_screen.py",
    "test_fixed_script.py",
    "test_gnucash_screen.py",
    "test_repair_screen.py",
    "test_replay_screen.py",
    "test_workflow_screen.py",
]
collect_ignore: list[str] = [] if sys.platform == "linux" else DESKTOP_TESTS
