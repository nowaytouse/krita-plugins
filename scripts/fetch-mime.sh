#!/bin/bash
# Only extract the XML from the pinned Homebrew shared-mime-info 2.5.1 Sonoma bottle.
set -euo pipefail
dest=$1
tmp=$(mktemp -d "$(dirname "$dest")/mime.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
bottle=c7951cc3967666ed9197cf8c5415cfd0846844b67d9c9daa061142b06f4af668
xml=fca2775a037ee19846281cdcbaa36792467d526a060398d1a02e0186b503ea0d
# GHCR accepts the public anonymous pull marker. No account or token exchange.
curl --disable --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --retry 2 --connect-timeout 15 --max-time 120 --max-filesize 16777216 \
    -H 'Authorization: Bearer QQ==' \
    "https://ghcr.io/v2/homebrew/core/shared-mime-info/blobs/sha256:$bottle" -o "$tmp/bottle.tar.gz"
(
    cd "$tmp"
    printf '%s  bottle.tar.gz\n' "$bottle" | shasum -a 256 -c -
    tar -xOzf bottle.tar.gz shared-mime-info/2.5.1/share/mime/packages/freedesktop.org.xml > mime.xml
    printf '%s  mime.xml\n' "$xml" | shasum -a 256 -c -
)
mv "$tmp/mime.xml" "$dest"
