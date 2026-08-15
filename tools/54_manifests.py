#!/usr/bin/env python3
"""Write manifest.json, review-manifest.json and ATTRIBUTION.md.

HARD RULE, enforced here rather than trusted: a file missing any attribution
field does not enter a manifest and does not ship. Those are listed in
reports/attribution-incomplete.csv.

Attribution fields are the ones that carry a legal obligation: recordist name and
profile, the sound page, and the licence name, version and URL. Category and
description are curation metadata, not attribution -- a file can ship
uncategorised (into 00_unsorted) with complete credits, which is exactly what the
five unmatched files do.

Description falls back to the Freesound title where the curation document has no
row, and records which source it came from, so nothing ships with an empty
description and nothing pretends to a provenance it does not have.

Files in review/ get their own manifest with the same schema, so promoting one
later is a move plus a merge rather than a reprocess.
"""

import csv
import hashlib
import json
import os
import subprocess
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline_common import BASE, REPORTS, load_csv

MANIFEST = os.path.join(BASE, "manifest.json")
REVIEW_MANIFEST = os.path.join(BASE, "review-manifest.json")
ATTRIBUTION = os.path.join(BASE, "ATTRIBUTION.md")

SCHEMA_VERSION = 1
BED_TARGET_DB = -43.5

REQUIRED_ATTRIB = ["recordist_name", "recordist_url", "sound_page_url",
                   "licence_name", "licence_version", "licence_url"]

MODIFIED_NOTE = (
    "Trimmed to its longest clean section, level matched to a common ambience "
    "bed level with a single static gain (no dynamic range compression was "
    "applied at any point), and re-encoded to Opus.")

TIERS = [
    (1, "CC0 1.0 Universal (public domain dedication)",
     "These recordists placed their work in the public domain. Credit is not "
     "required. It is given here anyway, because the work deserves it."),
    (2, "Creative Commons Attribution (CC BY)",
     "Attribution is required. Each entry names the recordist, links to the "
     "original sound page, and states that the recording was modified."),
    (3, "Creative Commons Attribution-NonCommercial (CC BY-NC) and similar",
     "Attribution is required AND commercial use is restricted. Check each "
     "entry's conditions before shipping this library in anything commercial."),
]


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
        "duration_seconds": round(float(fmt.get("duration") or 0.0), 3),
        "file_size_bytes": int(fmt.get("size") or os.path.getsize(path)),
        "bitrate": int(float(fmt.get("bit_rate") or 0)),
        "sample_rate": int(st.get("sample_rate") or 0),
        "channels": int(st.get("channels") or 0),
        "codec": st.get("codec_name", ""),
    }


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def clean_title(name, fallback):
    n = (name or "").strip()
    if not n:
        n = os.path.splitext(fallback)[0]
    for ext in (".wav", ".WAV", ".aiff", ".aif", ".flac", ".mp3", ".MP3",
                ".Wav"):
        if n.endswith(ext):
            n = n[: -len(ext)]
    return n.strip() or os.path.splitext(fallback)[0]


def main():
    enc = {r["filename"]: r for r in load_csv("encode-log.csv")}
    attrib = {r["filename"]: r for r in load_csv("attribution-verified.csv")}
    bed = {r["filename"]: r for r in load_csv("bed-target.csv")}
    repairs = {r["filename"]: r for r in load_csv("excision-repairs.csv")}
    clipped = {r["filename"]: r for r in load_csv("clipped-sources.csv")}
    retrim = {r["filename"]: r for r in load_csv("retrim-plan.csv")}
    dcrow = {r["filename"]: r for r in load_csv("dc-offset.csv")}
    with open(os.path.join(BASE, "work", "output-levels.json"),
              encoding="utf-8") as fh:
        levels = json.load(fh)

    ship, review, incomplete = [], [], []
    used_ids = {}

    for base, e in sorted(enc.items()):
        if not e["status"].startswith("ok"):
            incomplete.append({
                "filename": base, "sound_id": e.get("sound_id", ""),
                "output": e.get("output", ""),
                "missing_fields": "encode_failed",
                "consequence": "excluded from every manifest; will not ship",
            })
            continue

        out_rel = e["output"]
        out_abs = os.path.join(BASE, out_rel)
        a = attrib.get(base, {})
        missing = [f for f in REQUIRED_ATTRIB if not (a.get(f) or "").strip()]
        if not os.path.isfile(out_abs):
            missing.append("output_file_present")
        if missing:
            incomplete.append({
                "filename": base, "sound_id": a.get("sound_id", ""),
                "output": out_rel,
                "missing_fields": ", ".join(missing),
                "consequence": "excluded from every manifest; will not ship",
            })
            continue

        info = probe(out_abs)
        if info is None:
            incomplete.append({
                "filename": base, "sound_id": a.get("sound_id", ""),
                "output": out_rel, "missing_fields": "unreadable_output",
                "consequence": "excluded from every manifest; will not ship",
            })
            continue

        sid = a.get("sound_id") or base.split("__", 1)[0]
        entry_id = sid
        if sid in used_ids:
            used_ids[sid] += 1
            entry_id = f"{sid}-{used_ids[sid]}"
        else:
            used_ids[sid] = 1

        desc = (a.get("audible") or "").strip()
        desc_source = "curation document"
        if not desc:
            desc = clean_title(a.get("sound_name"), base)
            desc_source = "derived from the Freesound title (no document row)"

        b = bed.get(base, {})
        lv = levels.get(base, {})
        rt = retrim.get(base, {})
        rep = repairs.get(base, {})
        excised = rep.get("status") == "repaired"

        cond = (a.get("conditions") or "").strip()
        if cond.lower() in ("none", ""):
            cond = ""

        entry = {
            "id": entry_id,
            "freesound_sound_id": sid,
            "category_number": (int(a["category_number"])
                                if (a.get("category_number") or "").isdigit()
                                else None),
            "category_name": a.get("category_name") or None,
            "group": (out_rel.split("/")[1] if out_rel.startswith("final/")
                      else (b.get("group") or "00_unsorted")),
            "display_name": clean_title(a.get("sound_name"), base),
            "description": desc,
            "description_source": desc_source,
            "filename": os.path.basename(out_abs),
            "original_filename": base,
            "path": out_rel,
            "duration_seconds": info["duration_seconds"],
            "file_size_bytes": info["file_size_bytes"],
            "sha256": sha256_of(out_abs),
            "bitrate": info["bitrate"],
            "sample_rate": info["sample_rate"],
            "channels": info["channels"],
            "codec": info["codec"],
            "source_lossy": str(e.get("source_lossy", "")).lower() in
                            ("true", "1", "yes"),
            "loudness": {
                "bed_level_db": (float(e["out_bed_db"])
                                 if e.get("out_bed_db") else None),
                "bed_target_db": BED_TARGET_DB,
                "bed_shortfall_db": (float(e["shortfall_db"])
                                     if e.get("shortfall_db") else 0.0),
                # Measured on the encoded audio, not predicted at plan time.
                # This is what the app must add to bring the file to the common
                # bed level; it provides 0 to +12 dB.
                "makeup_gain_needed_db": (round(BED_TARGET_DB - float(e["out_bed_db"]), 2)
                                          if e.get("out_bed_db") else None),
                "needs_high_makeup": (bool(e.get("out_bed_db")) and
                                      (BED_TARGET_DB - float(e["out_bed_db"])) > 12.0),
                "true_peak_dbtp": (float(e["out_true_peak_dbtp"])
                                   if e.get("out_true_peak_dbtp") else None),
                "static_gain_applied_db": (float(e["gain_applied_db"])
                                           if e.get("gain_applied_db") else None),
                "dynamic_range_compression_applied": False,
            },
            "loop": {
                # Recorded for every file so the app can compensate at playback
                # for whatever mismatch remains after re-trimming.
                "head_level_db": _f(lv.get("head_level_db")),
                "tail_level_db": _f(lv.get("tail_level_db")),
                "head_tail_mismatch_db": _f(lv.get("loop_mismatch_db")),
                "within_3db": lv.get("loop_within_3db") == "yes",
                "retrimmed_for_loop_match": rt.get("action") == "retrim",
                "retrim_cut_seconds": _f(rt.get("cut_s")),
            },
            "dc_offset_removed": (dcrow.get(base, {}).get("nontrivial")
                                  == "yes"),
            "excised": excised,
            "excision": ({
                "interior_spans_in_source": rep.get("interior_spans", ""),
                "interior_excised_ms": rep.get("interior_excised_ms", "0"),
                "trim_edge_moves": rep.get("edge_moves", ""),
                "joins": int(rep.get("joins") or 0),
                "method": "power-preserving qsin crossfade across each span",
            } if excised else None),
            "attribution": {
                "recordist_name": a["recordist_name"],
                "recordist_profile_url": a["recordist_url"],
                "sound_page_url": a["sound_page_url"],
                "licence_name": a["licence_name"],
                "licence_short": a.get("licence_short", ""),
                "licence_version": a["licence_version"],
                "licence_url": a["licence_url"],
                "licence_tier": (int(a["licence_tier"])
                                 if str(a.get("licence_tier", "")).isdigit()
                                 else None),
                "extra_conditions": cond,
                "modified": True,
                "modification_note": MODIFIED_NOTE,
            },
        }

        if out_rel.startswith("final/"):
            ship.append(entry)
        elif out_rel.startswith("review/loop-mismatch"):
            entry["review"] = {
                "excluded": False,
                "folder": "review/loop-mismatch",
                "reasons": ("head/tail level difference above 8 dB: a step at "
                            "the loop point rather than a drift, and too large "
                            "for playback compensation to hide"),
                "restorable": True,
            }
            review.append(entry)
        elif out_rel.startswith("excluded/non-commercial"):
            entry["review"] = {
                "excluded": True,
                "folder": "excluded/non-commercial",
                "reasons": ("CC BY-NC: commercial-use ambiguity not worth "
                            "carrying under a donation-funded entity"),
                "restorable": True,
            }
            review.append(entry)
        elif out_rel.startswith("review/too-quiet"):
            entry["review"] = {
                "excluded": False,
                "folder": "review/too-quiet",
                "reasons": ("needs more than 12 dB of makeup gain, which is more "
                            "than the app provides"),
                "restorable": True,
            }
            review.append(entry)
        elif out_rel.startswith("excluded/dual-mono"):
            # Ruled out, but kept restorable: the entry stays in the
            # non-shipping manifest with the exclusion recorded, so putting one
            # back is a file move plus clearing a flag.
            entry["review"] = {
                "folder": "excluded/dual-mono",
                "excluded": True,
                "reasons": ("channels bit-identical: a mono recording in a "
                            "stereo container"),
                "restorable": True,
            }
            review.append(entry)
        elif out_rel.startswith("excluded/"):
            continue
        else:
            cl = clipped.get(base, {})
            entry["review"] = {
                "excluded": False,
                "folder": os.path.dirname(out_rel),
                "reasons": e.get("route_reasons", ""),
                "clipping_classification": cl.get("classification", ""),
                "clipping_audibility": cl.get("audibility", ""),
                "clipping_reasoning": cl.get("reasoning", ""),
                "duration_hms": b.get("duration_hms", ""),
            }
            review.append(entry)

    common = {
        "schema_version": SCHEMA_VERSION,
        "library": "Surroundings ambience library",
        "loudness_model": "common ambience bed level, static gain only",
        "bed_target_db": BED_TARGET_DB,
        "loop_note": ("head_level_db and tail_level_db are the measured "
                     "levels of each file's first and last seconds; the app "
                     "can use their difference to compensate at the loop "
                     "point"),
        "bed_definition": ("median of per-100 ms RMS windows, measured through a "
                          "20 Hz high-pass, after discarding windows more than "
                          "6 dB above the median as transient-dominated"),
        "true_peak_ceiling_dbtp": -2.0,
        "dynamic_range_compression_applied_anywhere": False,
        "fade_ms": 50,
        "fade_note": ("50 ms only: these files loop and the app crossfades 2-3 s "
                      "at the loop point, so the audio stays at full level to "
                      "both edges"),
    }

    with open(MANIFEST, "w", encoding="utf-8") as fh:
        json.dump({**common, "sound_count": len(ship), "sounds": ship}, fh,
                  indent=2, ensure_ascii=False)
        fh.write("\n")
    with open(REVIEW_MANIFEST, "w", encoding="utf-8") as fh:
        json.dump({**common, "note": ("held for listening review; not part of "
                                     "the shipped library until promoted"),
                   "sound_count": len(review), "sounds": review}, fh,
                  indent=2, ensure_ascii=False)
        fh.write("\n")

    with open(os.path.join(REPORTS, "attribution-incomplete.csv"), "w",
              newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["filename", "sound_id", "output",
                                           "missing_fields", "consequence"])
        w.writeheader()
        w.writerows(incomplete)

    write_attribution(ship, review)

    tiers = defaultdict(int)
    for e in ship:
        tiers[e["attribution"]["licence_tier"]] += 1
    print(f"manifest.json        : {len(ship)} shipped sounds")
    print(f"review-manifest.json : {len(review)} held for review")
    print(f"excluded from both   : {len(incomplete)}")
    print(f"shipped by tier      : CC0 {tiers[1]}, CC BY {tiers[2]}, "
          f"NC/other {tiers[3]}")
    print(f"lossy sources shipped: "
          f"{sum(1 for e in ship if e['source_lossy'])}")
    return 0


def write_attribution(ship, review):
    L = []
    L.append("# Credits and licences")
    L.append("")
    L.append("Every recording in this library was made by someone else and "
             "shared under a licence that permits reuse. This page names them "
             "all.")
    L.append("")
    total = sum(e["duration_seconds"] for e in ship)
    L.append(f"**{len(ship)} recordings**, {total / 3600:.1f} hours in total, "
             f"sourced from [Freesound](https://freesound.org/).")
    L.append("")
    L.append("**Every recording here has been modified.** Each was trimmed to "
             "its longest clean section, level matched to a common ambience bed "
             "level using a single static gain, and re-encoded to Opus. No "
             "dynamic range compression was applied to any file. None is "
             "presented as the recordist's original.")
    L.append("")

    nc = [e for e in ship if e["attribution"]["licence_tier"] == 3]
    cond = [e for e in ship if e["attribution"]["extra_conditions"]]
    L.append("## Read this first")
    L.append("")
    L.append(f"**{len(nc)} recordings are NonCommercial (CC BY-NC).** They may "
             f"not be used in anything materially profit-making. If this library "
             f"is ever monetised they must be removed or relicensed.")
    L.append("")
    for e in nc:
        a = e["attribution"]
        L.append(f"- **[{e['display_name']}]({a['sound_page_url']})** by "
                 f"[{a['recordist_name']}]({a['recordist_profile_url']}) — "
                 f"{a['licence_short']}"
                 + (f" — {a['extra_conditions']}" if a["extra_conditions"]
                    else ""))
    L.append("")
    L.append(f"**{len(cond)} recordings carry conditions beyond their "
             f"licence.** These are the recordists' own words, and some are "
             f"binding:")
    L.append("")
    for e in sorted(cond, key=lambda e: e["freesound_sound_id"]):
        a = e["attribution"]
        L.append(f"- **[{e['display_name']}]({a['sound_page_url']})** by "
                 f"[{a['recordist_name']}]({a['recordist_profile_url']}) "
                 f"({a['licence_short']}) — {a['extra_conditions']}")
    L.append("")
    L.append("> **445956** was uploaded by Yarmonics but **recorded by Martin "
             "Scaiff**. Both must be credited by name: the entry below names "
             "Yarmonics as the uploader, and Martin Scaiff is the recordist.")
    L.append("")
    L.append("---")
    L.append("")

    def block(entries, heading, blurb):
        L.append(f"## {heading}")
        L.append("")
        L.append(blurb)
        L.append("")
        L.append(f"{len(entries)} recordings.")
        L.append("")
        for e in sorted(entries, key=lambda x: (x["category_number"] or 99,
                                                x["display_name"].lower())):
            a = e["attribution"]
            cat = (f"category {e['category_number']}, {e['category_name']}"
                   if e["category_number"] else "uncategorised")
            L.append(f"- **[{e['display_name']}]({a['sound_page_url']})** "
                     f"by [{a['recordist_name']}]({a['recordist_profile_url']}) "
                     f"— [{a['licence_short'] or a['licence_name']}]"
                     f"({a['licence_url']}) — {cat} — "
                     f"*modified: trimmed, level matched and re-encoded*")
            if a["extra_conditions"]:
                L.append(f"    - Condition from the recordist: "
                         f"{a['extra_conditions']}")
        L.append("")

    by_tier = defaultdict(list)
    for e in ship:
        by_tier[e["attribution"]["licence_tier"]].append(e)
    for tier, heading, blurb in TIERS:
        if by_tier.get(tier):
            block(by_tier[tier], heading, blurb)

    if review:
        L.append("---")
        L.append("")
        L.append("## Held for review — not currently shipping")
        L.append("")
        L.append("These recordings were processed but are held back pending a "
                 "listening check. They are credited here so that promoting any "
                 "of them requires no further attribution work.")
        L.append("")
        rt = defaultdict(list)
        for e in review:
            rt[e["attribution"]["licence_tier"]].append(e)
        for tier, heading, _ in TIERS:
            if rt.get(tier):
                L.append(f"### {heading}")
                L.append("")
                for e in sorted(rt[tier], key=lambda x: x["display_name"].lower()):
                    a = e["attribution"]
                    L.append(f"- **[{e['display_name']}]({a['sound_page_url']})** "
                             f"by [{a['recordist_name']}]"
                             f"({a['recordist_profile_url']}) — "
                             f"[{a['licence_short'] or a['licence_name']}]"
                             f"({a['licence_url']}) — held in "
                             f"`{e['review']['folder']}` — "
                             f"*modified: trimmed, level matched and re-encoded*")
                    if a["extra_conditions"]:
                        L.append(f"    - Condition from the recordist: "
                                 f"{a['extra_conditions']}")
                L.append("")

    L.append("## Licence texts")
    L.append("")
    seen = {}
    for e in ship + review:
        a = e["attribution"]
        seen[a["licence_url"]] = a["licence_name"]
    for url, name in sorted(seen.items(), key=lambda kv: kv[1]):
        L.append(f"- [{name}]({url})")
    L.append("")

    with open(ATTRIBUTION, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))


if __name__ == "__main__":
    sys.exit(main())
