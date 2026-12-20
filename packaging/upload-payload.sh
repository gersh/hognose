#!/bin/sh
# Puts the payload (packaging/payload.sh) where the installers' CI reads it: payload.tar.gz on
# the branch installer-payload, a branch of data alone (no shared history with the code). CI
# can't build Rattle programs itself (that takes hours and 32 GB), so whoever changes the
# browser runs this after building it:
#     bazel build -c opt //gui //browse && packaging/upload-payload.sh
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
branch=installer-payload
remote=$(git -C "$root" remote get-url origin)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$here/payload.sh" "$work/payload.tar.gz" > /dev/null
commit=$(git -C "$root" rev-parse HEAD)
git init -q "$work/repo"
cd "$work/repo"
if git fetch -q "$remote" "$branch" 2>/dev/null; then
    git checkout -q -b "$branch" FETCH_HEAD
else
    git checkout -q --orphan "$branch"
fi
cp "$work/payload.tar.gz" payload.tar.gz
printf 'The programs the installers package, built from %s. See packaging/README.md.\n' "$commit" > README
git add payload.tar.gz README
git -c user.name="$(git -C "$root" config user.name)" -c user.email="$(git -C "$root" config user.email)" \
    commit -q -m "payload from $commit"
git push -q "$remote" "HEAD:refs/heads/$branch"
echo "pushed payload.tar.gz to $branch (built from $(echo "$commit" | cut -c1-7))"
