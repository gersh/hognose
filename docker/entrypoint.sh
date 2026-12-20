#!/bin/sh
# Starts the https helper, then a browser with the arguments given to `docker run`.
set -eu
export HOGNOSE_HELPER=/run/hognose-helper
https-helper.sh "$HOGNOSE_HELPER" > /dev/null &
while [ ! -p "$HOGNOSE_HELPER/response" ]; do sleep 0.1; done
# `gui ...` is the graphical browser, over VNC on the container's port 5900; anything else is
# the text browser's arguments.
if [ "${1:-}" = gui ]; then
  shift
  exec gui --listen 0.0.0.0:5900 --fonts /usr/local/share/hognose/fonts "$@"
fi
exec browse "$@"
