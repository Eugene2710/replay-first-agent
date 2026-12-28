"""Leave the desktop tests out on computers that cannot load the Linux accessibility library."""

import sys

# A failed import inside the container must stay an error there, so this checks only the system.
collect_ignore: list[str] = (
    [] if sys.platform == "linux" else ["test_desktop.py", "test_fixed_script.py"]
)
