#!/bin/sh
# Starts the https helper, then the browser with the arguments given to `docker run`.
set -eu
export HOGNOSE_HELPER=/run/hognose-helper
https-helper.sh "$HOGNOSE_HELPER" > /dev/null &
while [ ! -p "$HOGNOSE_HELPER/response" ]; do sleep 0.1; done
exec browse "$@"
