#!/usr/bin/env bash
# Closes GnuCash without saving, and opens it again on a fresh copy of the test book.
set -euo pipefail

# Wait until it has really gone, or it could still write into the new folder.
while pkill --exact gnucash; do sleep 0.2; done

# Removing the whole folder also clears the lock file that a closed GnuCash leaves behind.
rm -rf "$HOME/book"
mkdir "$HOME/book"
cp /project/samples/test-books.gnucash "$HOME/book/"

# In its own session, so that it keeps running after the test or command that called this script.
setsid gnucash "$HOME/book/test-books.gnucash" > "$HOME/gnucash.log" 2>&1 < /dev/null &
