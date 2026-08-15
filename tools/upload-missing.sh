#!/usr/bin/env bash
#
# Upload only the assets a release does not already have.
#
# Exists because the full upload is roughly 1.1 GiB and any interruption, a
# timeout or a dropped connection, would otherwise mean starting again. Run it
# as many times as it takes; it is idempotent and it only ever adds what is
# missing.
#
#   tools/upload-missing.sh <tag> [source-dist-dir]
#
set -euo pipefail

TAG="${1:?usage: upload-missing.sh <tag> [source-dist-dir]}"
DIST="${2:-$HOME/Desktop/Ambient Sounds/dist}"
REPO="Kamsiob/meedwell-surroundings"

# What the release already holds, by name.
existing="$(gh release view "$TAG" --repo "$REPO" --json assets --jq '.assets[].name' | sort)"

pending=0
uploaded=0

maybe_upload() {
  local f="$1" name
  name="$(basename "$f")"
  if printf '%s\n' "$existing" | grep -qxF "$name"; then
    return 0
  fi
  echo "  -> $name ($(du -h "$f" | cut -f1))"
  gh release upload "$TAG" "$f" --repo "$REPO" --clobber >/dev/null
  uploaded=$((uploaded+1))
}

while IFS= read -r -d '' f; do
  maybe_upload "$f"
done < <(find "$DIST/packs" -maxdepth 1 -type f \( -name '*.tar.gz' -o -name '*.manifest.json' \) -print0 | sort -z)

while IFS= read -r -d '' f; do
  maybe_upload "$f"
done < <(find "$DIST/files" -type f -name '*.opus' -print0 | sort -z)

maybe_upload "$DIST/manifest.json"

echo "Uploaded $uploaded asset(s) this run."
