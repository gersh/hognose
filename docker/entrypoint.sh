#!/bin/sh
# Starts a browser with the arguments given to `docker run`.
set -eu
# `gui ...` is the graphical browser, over VNC on the container's port 5900; anything else is
# the text browser's arguments.
if [ "${1:-}" = gui ]; then
  shift
  exec gui --listen 0.0.0.0:5900 --fonts /usr/local/share/hognose/fonts "$@"
fi
exec browse "$@"
