#!/usr/bin/env bash
#
# Publish the Surroundings library as a GitHub release.
#
# Run it again for every library update. It is written to be repeatable rather
# than reconstructed from memory, which is why every path is quoted and every
# loop is null-delimited: the source directory is "~/Desktop/Ambient Sounds",
# and an unquoted path there silently becomes two arguments.
#
#   tools/publish.sh <tag> [source-dist-dir]
#
# Example:
#   tools/publish.sh library-v1.0.0 "$HOME/Desktop/Ambient Sounds/dist"
#
# What it does, in order:
#   1. Refuses to run if any manifest entry has incomplete attribution.
#   2. Refuses to run if any audio has crept into git.
#   3. Creates the release.
#   4. Uploads the packs, the individual files and the manifest.
#   5. Downloads every asset back and re-checks its SHA-256 against the manifest.
#
# Step 5 is not optional. An upload that silently truncated is worse than one
# that failed, because it fails later, on somebody else's phone, as an audio
# glitch indistinguishable from a decoder bug.
#
set -euo pipefail

TAG="${1:?usage: publish.sh <tag> [source-dist-dir]}"
DIST="${2:-$HOME/Desktop/Ambient Sounds/dist}"
REPO="Kamsiob/meedwell-surroundings"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

say() { printf '\n=== %s ===\n' "$1"; }

[ -d "$DIST" ] || { echo "No dist directory at: $DIST"; exit 1; }
[ -f "$DIST/manifest.json" ] || { echo "No manifest at: $DIST/manifest.json"; exit 1; }
command -v gh >/dev/null || { echo "gh is not installed"; exit 1; }

# ---------------------------------------------------------------------------
say "1. Attribution completeness"
# ---------------------------------------------------------------------------
# The hard rule: a file missing any attribution field does not get uploaded and
# does not enter the manifest. Credit is the condition of shipping the file at
# all, not a display detail, so this check comes before anything else happens.
python3 - "$DIST/manifest.json" <<'PY'
import json, sys
REQUIRED = ["recordist_name", "sound_page_url", "licence_name",
            "licence_version", "licence_url", "modification_note"]
m = json.load(open(sys.argv[1]))
bad = []
for s in m["sounds"]:
    a = s.get("attribution") or {}
    missing = [f for f in REQUIRED if not a.get(f)]
    if a.get("modified") is not True:
        missing.append("modified")
    if missing:
        bad.append((s.get("filename", "?"), missing))
if bad:
    print(f"REFUSING TO PUBLISH. {len(bad)} entries have incomplete attribution:")
    for f, miss in bad:
        print(f"  {f}: missing {', '.join(miss)}")
    sys.exit(1)
print(f"  {len(m['sounds'])} entries, every required attribution field present.")
PY

# ---------------------------------------------------------------------------
say "2. No audio in git"
# ---------------------------------------------------------------------------
# Checked against what git actually tracks rather than against .gitignore,
# because .gitignore does not apply to a file that was already added.
tracked_audio="$(cd "$HERE" && git ls-files | grep -iE '\.(opus|wav|flac|aiff?|mp3|m4a|ogg|tar\.gz|zip)$' || true)"
if [ -n "$tracked_audio" ]; then
  echo "REFUSING TO PUBLISH. Audio or archives are tracked in git:"
  printf '  %s\n' $tracked_audio
  exit 1
fi
echo "  Nothing audio-shaped is tracked. Repository is text only."

# ---------------------------------------------------------------------------
say "3. Creating the release $TAG"
# ---------------------------------------------------------------------------
if gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
  echo "  Release $TAG already exists, reusing it."
else
  gh release create "$TAG" --repo "$REPO" \
    --title "Surroundings library $TAG" \
    --notes-file "$HERE/tools/release-notes.md"
  echo "  Created."
fi

# ---------------------------------------------------------------------------
say "4. Uploading assets"
# ---------------------------------------------------------------------------
# --clobber so a re-run repairs a partial upload rather than erroring.
upload() {
  local f="$1"
  echo "  -> $(basename "$f") ($(du -h "$f" | cut -f1))"
  gh release upload "$TAG" "$f" --repo "$REPO" --clobber >/dev/null
}

# The manifest first, so a consumer that polls never sees assets without it.
upload "$DIST/manifest.json"

# The nine group packs, the bundled pack, and their per-pack manifests.
while IFS= read -r -d '' f; do upload "$f"; done \
  < <(find "$DIST/packs" -maxdepth 1 -type f \( -name '*.tar.gz' -o -name '*.manifest.json' \) -print0 | sort -z)

# Every individual recording, so one file can be fetched without its pack.
while IFS= read -r -d '' f; do upload "$f"; done \
  < <(find "$DIST/files" -type f -name '*.opus' -print0 | sort -z)

# ---------------------------------------------------------------------------
say "5. Verifying every uploaded asset by downloading it back"
# ---------------------------------------------------------------------------
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

python3 - "$DIST/manifest.json" "$TMP/expected.tsv" <<'PY'
import json, sys, os
m = json.load(open(sys.argv[1]))
rows = []
for s in m["sounds"]:
    rows.append((os.path.basename(s["path"]), s["sha256"]))
for p in m.get("packs", []):
    rows.append((os.path.basename(p["archive"]), p["sha256"]))
with open(sys.argv[2], "w") as fh:
    for name, digest in rows:
        fh.write(f"{name}\t{digest}\n")
print(f"  {len(rows)} assets to verify.")
PY

fail=0
checked=0
while IFS=$'\t' read -r name expected; do
  gh release download "$TAG" --repo "$REPO" --pattern "$name" --dir "$TMP/dl" --clobber >/dev/null 2>&1 || {
    echo "  MISSING FROM RELEASE: $name"; fail=$((fail+1)); continue; }
  actual="$(sha256sum "$TMP/dl/$name" | cut -d' ' -f1)"
  if [ "$actual" != "$expected" ]; then
    echo "  HASH MISMATCH: $name"
    echo "    expected $expected"
    echo "    actual   $actual"
    fail=$((fail+1))
  fi
  rm -f "$TMP/dl/$name"
  checked=$((checked+1))
done < "$TMP/expected.tsv"

echo
if [ "$fail" -ne 0 ]; then
  echo "VERIFICATION FAILED: $fail of $checked assets are wrong or missing."
  exit 1
fi
echo "All $checked assets verified byte for byte against the manifest."

say "The manifest URL for the app"
echo "https://github.com/$REPO/releases/latest/download/manifest.json"
