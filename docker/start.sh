#!/usr/bin/env bash
# Starts the virtual screen, the accessibility bus, the viewer and GnuCash inside the container.
set -euo pipefail

# Left behind when a stopped container is started again. Both would block a new start.
rm -f /tmp/.X99-lock /tmp/session-bus

Xvfb "$DISPLAY" -screen 0 1280x900x24 -nolisten tcp &
# Programs that start before the screen is ready would exit, so wait for its socket.
until [ -S /tmp/.X11-unix/X99 ]; do sleep 0.1; done

dbus-daemon --session --address="$DBUS_SESSION_BUS_ADDRESS" --fork
openbox &
x11vnc -display "$DISPLAY" -localhost -forever -shared -nopw -quiet &
websockify --web /usr/share/novnc 6080 localhost:5900 &

# A fresh copy on every start. Removing the whole folder also clears an old lock file.
rm -rf "$HOME/book"
mkdir "$HOME/book"
cp samples/test-books.gnucash "$HOME/book/"

# The container lives as long as GnuCash does.
exec gnucash "$HOME/book/test-books.gnucash"
