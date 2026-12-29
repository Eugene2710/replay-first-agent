# A virtual desktop with GnuCash, which code can operate and a person can watch.
FROM ubuntu:24.04

RUN apt-get update && apt-get install --yes --no-install-recommends \
        at-spi2-core dbus gnucash novnc openbox python3-pyatspi python3-venv \
        scrot websockify x11vnc xclip xdotool xvfb \
    && rm -rf /var/lib/apt/lists/*

# Show dates as 2026-12-22 (3). The default shows two digits of the year, and cut a typed
# 12/22/2026 down to 12/22/20 without an error.
RUN cd /usr/share/glib-2.0/schemas \
    && printf '[org.gnucash.GnuCash.general]\ndate-format=3\n' > 90_dates.gschema.override \
    && /usr/lib/*/glib-2.0/glib-compile-schemas .

RUN useradd --create-home agent
WORKDIR /project

# The same locked Python packages as on the Mac. The system's packages stay visible, because the
# accessibility library is only available from Ubuntu.
COPY --from=ghcr.io/astral-sh/uv:0.9.20 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
RUN uv venv --python /usr/bin/python3 --system-site-packages /opt/venv \
    && uv sync --locked --no-install-project

# Only the Chromium without a window: a visible browser could take the keyboard from GnuCash.
# In a shared folder, because this runs as root and the browser is started by another user.
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
# Its installer needs libatomic1, and stops without it on ARM.
RUN apt-get update && apt-get install --yes --no-install-recommends libatomic1 \
    && /opt/venv/bin/playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*

# The experiment renames a box in the window for a new bill, to test a screen that really changed.
RUN chown agent /usr/share/gnucash/gtkbuilder/dialog-invoice.glade

USER agent

# Fixed addresses, so that a test started later with "docker compose exec" finds the same desktop.
ENV DISPLAY=:99 \
    DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/session-bus \
    LANG=C.UTF-8 \
    PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/project/src

COPY docker/start.sh /usr/local/bin/start-desktop
COPY docker/open-fresh-book.sh /usr/local/bin/open-fresh-book
CMD ["start-desktop"]
