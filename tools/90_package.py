#!/usr/bin/env python3
"""Package the library locally: nine group packs, individual files, manifests.

Produces, under dist/:

  packs/<group>.tar.gz          one archive per category group
  packs/<group>.manifest.json   that pack's own manifest
  packs/<group>.tar.gz.sha256   checksum of the archive itself
  files/<group>/<name>.opus     individual downloads, hard-linked so the
                                per-file option costs no extra disk
  manifest.json                 top level: every file AND every pack, with hashes
  ATTRIBUTION.md                final credits

Nothing is renamed and nothing is uploaded.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline_common import BASE

# Shipped inside the app. Excluded from the category packs so a user who
# installs a pack does not download a file they already have.
BUNDLED_IDS = {"169031", "328293", "501417"}

DIST = os.path.join(BASE, "dist")
PACKS = os.path.join(DIST, "packs")
FILES = os.path.join(DIST, "files")


def sha256_of(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def link_or_copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def main():
    with open(os.path.join(BASE, "manifest.json"), encoding="utf-8") as fh:
        man = json.load(fh)
    sounds = man["sounds"]

    shutil.rmtree(DIST, ignore_errors=True)
    os.makedirs(PACKS, exist_ok=True)
    os.makedirs(FILES, exist_ok=True)

    bundled = [e for e in sounds if e["freesound_sound_id"] in BUNDLED_IDS]
    by_group = defaultdict(list)
    bundled_by_group = defaultdict(list)
    for e in sounds:
        if e["freesound_sound_id"] in BUNDLED_IDS:
            bundled_by_group[e["group"]].append(e)
            continue
        by_group[e["group"]].append(e)
    for g in bundled_by_group:
        by_group.setdefault(g, [])

    # Bundled files are kept out of the PACKS, but they are still individually
    # downloadable: a user may want to replace one without reinstalling the app.
    for b in bundled:
        link_or_copy(os.path.join(BASE, b["path"]),
                     os.path.join(FILES, b["group"], b["filename"]))

    packs = []
    for group in sorted(by_group):
        entries = sorted(by_group[group], key=lambda e: e["filename"])

        # individual downloads, hard-linked
        for e in entries:
            link_or_copy(os.path.join(BASE, e["path"]),
                         os.path.join(FILES, group, e["filename"]))

        # the pack's own manifest, paths relative to the pack root
        pack_entries = []
        for e in entries:
            pe = dict(e)
            pe["path"] = f"{group}/{e['filename']}"
            pack_entries.append(pe)
        pack_manifest = {
            "schema_version": man["schema_version"],
            "pack": group,
            # Files in this category that ship inside the app instead of in this
            # pack. Listed so the app can display the category complete without
            # downloading anything twice.
            "bundled_in_this_category": [
                {"id": b["id"], "filename": b["filename"],
                 "category_number": b["category_number"],
                 "category_name": b["category_name"],
                 "display_name": b["display_name"],
                 "duration_seconds": b["duration_seconds"],
                 "sha256": b["sha256"],
                 "source": "bundled with the app"}
                for b in sorted(bundled_by_group.get(group, []),
                                key=lambda e: e["filename"])],
            "library": man["library"],
            "bed_target_db": man["bed_target_db"],
            "true_peak_ceiling_dbtp": man["true_peak_ceiling_dbtp"],
            "dynamic_range_compression_applied_anywhere": False,
            "fade_ms": man["fade_ms"],
            "sound_count": len(pack_entries),
            "total_duration_seconds": round(
                sum(e["duration_seconds"] for e in pack_entries), 3),
            "sounds": pack_entries,
        }
        mpath = os.path.join(PACKS, f"{group}.manifest.json")
        with open(mpath, "w", encoding="utf-8") as fh:
            json.dump(pack_manifest, fh, indent=2, ensure_ascii=False)
            fh.write("\n")

        # the archive: audio under <group>/, plus the manifest at the root
        tpath = os.path.join(PACKS, f"{group}.tar.gz")
        with tarfile.open(tpath, "w:gz", compresslevel=1) as tf:
            for e in entries:
                tf.add(os.path.join(BASE, e["path"]),
                       arcname=f"{group}/{e['filename']}")
            tf.add(mpath, arcname="manifest.json")

        digest = sha256_of(tpath)
        with open(tpath + ".sha256", "w", encoding="utf-8") as fh:
            fh.write(f"{digest}  {os.path.basename(tpath)}\n")

        packs.append({
            "pack": group,
            "archive": os.path.relpath(tpath, DIST),
            "manifest": os.path.relpath(mpath, DIST),
            "sound_count": len(entries),
            "audio_bytes": sum(e["file_size_bytes"] for e in entries),
            "archive_bytes": os.path.getsize(tpath),
            "duration_seconds": round(
                sum(e["duration_seconds"] for e in entries), 3),
            "sha256": digest,
        })
        print(f"  {group:<32} {len(entries):>3} files  "
              f"{os.path.getsize(tpath) / 2**20:>7.1f} MiB  "
              f"{sum(e['duration_seconds'] for e in entries) / 3600:>5.2f} h")

    top_bundled = [
        {"id": b["id"], "filename": b["filename"], "pack": b["group"],
         "category_number": b["category_number"], "sha256": b["sha256"],
         "duration_seconds": b["duration_seconds"],
         "file_size_bytes": b["file_size_bytes"]}
        for b in sorted(bundled, key=lambda e: e["filename"])]

    # top level manifest: every file and every pack
    top = {
        "schema_version": man["schema_version"],
        "library": man["library"],
        "generated_by": "scripts/90_package.py",
        "loudness_model": man["loudness_model"],
        "bed_target_db": man["bed_target_db"],
        "bed_definition": man["bed_definition"],
        "true_peak_ceiling_dbtp": man["true_peak_ceiling_dbtp"],
        "dynamic_range_compression_applied_anywhere": False,
        "fade_ms": man["fade_ms"],
        "fade_note": man["fade_note"],
        "loop_note": man.get("loop_note", ""),
        "sound_count": len(sounds),
        "total_duration_seconds": round(
            sum(e["duration_seconds"] for e in sounds), 3),
        "total_audio_bytes": sum(e["file_size_bytes"] for e in sounds),
        "packs": packs,
        "bundled_with_app": top_bundled,
        "sounds": [
            {**e, "individual_download": f"files/{e['group']}/{e['filename']}",
             "pack": e["group"]}
            for e in sorted(sounds, key=lambda e: (e["group"], e["filename"]))
        ],
    }
    with open(os.path.join(DIST, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(top, fh, indent=2, ensure_ascii=False)
        fh.write("\n")

    shutil.copy2(os.path.join(BASE, "ATTRIBUTION.md"),
                 os.path.join(DIST, "ATTRIBUTION.md"))

    total_archive = sum(p["archive_bytes"] for p in packs)
    total_audio = sum(p["audio_bytes"] for p in packs)
    print()
    print(f"  {'ALL PACKS':<32} {len(sounds):>3} files  "
          f"{total_archive / 2**20:>7.1f} MiB")
    print(f"  {'individual files (hard-linked)':<32} "
          f"{total_audio / 2**20:>11.1f} MiB of audio, no extra disk used")
    print(f"\n  everything option: {total_archive / 2**20:.1f} MiB as nine packs, "
          f"or {total_audio / 2**20:.1f} MiB as individual files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
