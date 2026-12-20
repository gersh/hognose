#!/bin/sh
# Uploads the payload (packaging/payload.sh) to the draft release that the installers' CI reads
# it from, since CI can't build Rattle programs (that takes hours and 32 GB). A draft is seen
# only by people with write access, so this publishes nothing.
#     packaging/upload-payload.sh [TAG]       (TAG defaults to "payload"; needs gh, logged in)
set -eu
tag=${1:-payload}
here=$(cd "$(dirname "$0")" && pwd)
repo=${GITHUB_REPOSITORY:-$(git -C "$here" remote get-url origin | sed -E 's#.*github.com[:/]##; s#\.git$##')}
file=$(mktemp -d)/payload.tar.gz
"$here/payload.sh" "$file" > /dev/null
id=$(gh api "repos/$repo/releases?per_page=100" --jq ".[] | select(.tag_name == \"$tag\") | .id" | head -n 1)
if [ -z "$id" ]; then
    id=$(gh api "repos/$repo/releases" -X POST -f tag_name="$tag" -f name="Installer payload ($tag), not a release" \
        -F draft=true -f body="The Rattle-built programs the installers' CI packages. Not for download." --jq .id)
fi
for old in $(gh api "repos/$repo/releases/$id/assets" --jq '.[] | select(.name == "payload.tar.gz") | .id'); do
    gh api -X DELETE "repos/$repo/releases/assets/$old"
done
gh api -X POST "https://uploads.github.com/repos/$repo/releases/$id/assets?name=payload.tar.gz" \
    -H "Content-Type: application/gzip" --input "$file" --jq '.name + " " + (.size | tostring) + " bytes"'
echo "uploaded to the draft release $tag (id $id) of $repo, from $(git -C "$here" rev-parse --short HEAD)"
