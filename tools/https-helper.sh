#!/bin/sh
# The https helper for `browse`, outside what is proved: it fetches https: URLs with curl.
#
# Rattle's standard library cannot start a process, so `browse` cannot run curl itself. Run this
# alongside it instead:
#
#     tools/https-helper.sh [DIR] &
#     export HOGNOSE_HELPER=DIR        # the directory it prints
#
# It makes two named pipes in DIR (by default a private directory under $XDG_RUNTIME_DIR or
# /tmp). For each request, `browse` writes one line to DIR/request: the URL, then, if the request
# has cookies, a tab and the Cookie header's value. It reads the raw HTTP/1.1 response from
# DIR/response: curl only makes the TLS connection, and `browse`'s
# own verified parser reads the status, headers, chunked body and redirects. Serve one browser
# at a time.
set -eu

dir=${1:-${XDG_RUNTIME_DIR:-/tmp}/hognose-helper-$(id -u)}
mkdir -p "$dir"
chmod 700 "$dir"
for p in request response; do
    [ -p "$dir/$p" ] || { rm -f "$dir/$p"; mkfifo -m 600 "$dir/$p"; }
done
echo "$dir"

tab=$(printf '\t')
while :; do
    IFS= read -r line < "$dir/request" || continue
    url=${line%%"$tab"*}
    cookie=
    case $line in
        *"$tab"*) cookie=${line#*"$tab"} ;;
    esac
    set --
    [ -n "$cookie" ] && set -- -H "Cookie: $cookie"
    case $url in
        https://*) ;;
        *) printf 'HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n' > "$dir/response"; continue ;;
    esac
    # --raw keeps the chunked framing, and --suppress-connect-headers hides a proxy's CONNECT
    # answer, so the response is what the server sent. No -L: browse follows redirects itself.
    curl --silent --show-error --include --raw --http1.1 --suppress-connect-headers \
        --max-time 30 --max-filesize 33554432 --proto =https \
        -H 'User-Agent: hognose/0.1' -H 'Accept: text/html, text/plain;q=0.9, */*;q=0.5' \
        -H 'Accept-Encoding: identity' "$@" \
        --url "$url" > "$dir/response" 2>/dev/null || true
done
