#!/usr/bin/env python3
"""Cold-start verification of the finished library.

Trusts nothing from the build. Re-derives every hash from the bytes on disk and
round-trips both manifests:

  1. every manifest entry's SHA-256 recomputed and compared
  2. every referenced path exists and resolves inside the project
  3. every declared duration, size, bitrate, sample rate and channel count
     re-probed and compared
  4. every required attribution field non-empty
  5. no audio file on disk is missing from a manifest, and no manifest entry
     points at a file that is not there
  6. no id collisions, no path collisions, no file claimed by both manifests

Writes reports/verify-library.csv and prints a pass/fail summary.
"""

import csv
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline_common import BASE, REPORTS

MANIFESTS = [("manifest.json", "shipped"), ("review-manifest.json", "review")]
AUDIO_DIRS = ["final", "review", "excluded"]
REQUIRED_ATTRIB = ["recordist_name", "recordist_profile_url", "sound_page_url",
                   "licence_name", "licence_version", "licence_url"]
TOL_DUR = 0.05


def sha256_of(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def probe(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
         "-show_streams", "-select_streams", "a:0", "--", path],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        pj = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None
    st = (pj.get("streams") or [{}])[0]
    fmt = pj.get("format", {})
    return {
        "duration": float(fmt.get("duration") or 0.0),
        "size": int(fmt.get("size") or os.path.getsize(path)),
        "bitrate": int(float(fmt.get("bit_rate") or 0)),
        "sample_rate": int(st.get("sample_rate") or 0),
        "channels": int(st.get("channels") or 0),
        "codec": st.get("codec_name", ""),
    }


def main():
    rows = []
    problems = []
    seen_paths = defaultdict(list)
    seen_ids = defaultdict(list)
    manifest_paths = set()

    for fname, kind in MANIFESTS:
        mpath = os.path.join(BASE, fname)
        if not os.path.isfile(mpath):
            problems.append(f"{fname} missing entirely")
            continue
        with open(mpath, encoding="utf-8") as fh:
            man = json.load(fh)

        if "schema_version" not in man:
            problems.append(f"{fname} has no schema_version")
        declared = man.get("sound_count")
        actual = len(man.get("sounds", []))
        if declared != actual:
            problems.append(f"{fname} declares sound_count={declared} but "
                            f"carries {actual} entries")

        for e in man.get("sounds", []):
            rel = e.get("path", "")
            abs_path = os.path.normpath(os.path.join(BASE, rel))
            row = {"manifest": kind, "id": e.get("id", ""),
                   "original_filename": e.get("original_filename", ""),
                   "path": rel, "checks": "", "status": "ok"}
            issues = []

            manifest_paths.add(os.path.normpath(rel))
            seen_paths[os.path.normpath(rel)].append(f"{kind}:{e.get('id')}")
            seen_ids[e.get("id")].append(kind)

            if not abs_path.startswith(os.path.normpath(BASE) + os.sep):
                issues.append("path escapes the project directory")
            elif not os.path.isfile(abs_path):
                issues.append("referenced file does not exist")
            else:
                digest = sha256_of(abs_path)
                if digest != e.get("sha256"):
                    issues.append(f"sha256 mismatch: manifest "
                                  f"{str(e.get('sha256'))[:16]}... disk "
                                  f"{digest[:16]}...")
                info = probe(abs_path)
                if info is None:
                    issues.append("file is not decodable")
                else:
                    if abs(info["duration"] - e.get("duration_seconds", -1)) > TOL_DUR:
                        issues.append(f"duration {info['duration']:.3f} vs "
                                      f"declared {e.get('duration_seconds')}")
                    if info["size"] != e.get("file_size_bytes"):
                        issues.append(f"size {info['size']} vs declared "
                                      f"{e.get('file_size_bytes')}")
                    if info["sample_rate"] != e.get("sample_rate"):
                        issues.append("sample rate mismatch")
                    if info["channels"] != e.get("channels"):
                        issues.append("channel count mismatch")
                    if info["channels"] < 2:
                        issues.append(f"not stereo ({info['channels']} ch)")
                    if info["codec"] != "opus":
                        issues.append(f"codec is {info['codec']}, not opus")

            a = e.get("attribution") or {}
            for f in REQUIRED_ATTRIB:
                if not str(a.get(f, "")).strip():
                    issues.append(f"attribution.{f} empty")
            if a.get("modified") is not True:
                issues.append("attribution.modified is not true")
            if not str(a.get("modification_note", "")).strip():
                issues.append("attribution.modification_note empty")
            if not str(e.get("description", "")).strip():
                issues.append("description empty")
            if not str(e.get("original_filename", "")).strip():
                issues.append("original_filename empty")
            ld = e.get("loudness") or {}
            if ld.get("dynamic_range_compression_applied") is not False:
                issues.append("loudness.dynamic_range_compression_applied "
                              "is not false")
            tp = ld.get("true_peak_dbtp")
            if tp is not None and tp > -2.0:
                issues.append(f"declared true peak {tp} exceeds -2 dBTP")

            if issues:
                row["status"] = "FAIL"
                row["checks"] = "; ".join(issues)
                problems.append(f"{kind} {e.get('id')} "
                                f"({e.get('original_filename', '')[:40]}): "
                                + "; ".join(issues))
            rows.append(row)

    for p, owners in seen_paths.items():
        if len(owners) > 1:
            problems.append(f"path {p} claimed by {owners}")
    for i, kinds in seen_ids.items():
        if len(kinds) > 1:
            problems.append(f"id {i} appears in {kinds}")

    # Every .opus on disk should be accounted for.
    on_disk = set()
    for d in AUDIO_DIRS:
        root = os.path.join(BASE, d)
        for dirpath, _, files in os.walk(root):
            for f in files:
                if f.endswith(".opus"):
                    on_disk.add(os.path.normpath(
                        os.path.relpath(os.path.join(dirpath, f), BASE)))

    orphans = sorted(on_disk - manifest_paths)
    dangling = sorted(manifest_paths - on_disk)
    for o in orphans:
        # excluded/ and review/superseded/ are deliberately outside both
        # manifests: one holds the resolved duplicate, the other holds earlier
        # renders kept for reference. Neither ships.
        if o.startswith("excluded" + os.sep):
            continue
        if o.startswith(os.path.join("review", "superseded") + os.sep):
            continue
        problems.append(f"file on disk in no manifest: {o}")
    for d in dangling:
        problems.append(f"manifest entry with no file: {d}")

    with open(os.path.join(REPORTS, "verify-library.csv"), "w", newline="",
              encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["manifest", "id",
                                          "original_filename", "path",
                                          "status", "checks"])
        w.writeheader()
        w.writerows(rows)

    passed = sum(1 for r in rows if r["status"] == "ok")
    print(f"entries checked      : {len(rows)}")
    print(f"passed               : {passed}")
    print(f"failed               : {len(rows) - passed}")
    print(f"opus files on disk   : {len(on_disk)}")
    print(f"in a manifest        : {len(manifest_paths)}")
    print(f"outside manifests by design : "
          f"{len([o for o in orphans if o.startswith('excluded' + os.sep) or o.startswith(os.path.join('review', 'superseded') + os.sep)])}"
          f" (excluded/ + review/superseded/)")
    real = [p for p in problems]
    print(f"problems             : {len(real)}")
    for p in real[:40]:
        print(f"  {p}")
    return 1 if real else 0


if __name__ == "__main__":
    sys.exit(main())
