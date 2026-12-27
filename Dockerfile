# A virtual desktop with GnuCash, which code can operate and a person can watch.
FROM ubuntu:24.04

RUN apt-get update && apt-get install --yes --no-install-recommends \
        at-spi2-core dbus gnucash novnc openbox python3-pyatspi python3-pytest \
        scrot websockify x11vnc xvfb \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home agent
USER agent
WORKDIR /project

# Fixed addresses, so that a test started later with "docker compose exec" finds the same desktop.
ENV DISPLAY=:99 \
    DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/session-bus \
    LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1

COPY docker/start.sh /usr/local/bin/start-desktop
CMD ["start-desktop"]
