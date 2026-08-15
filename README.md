# Meedwell Surroundings

The ambience library for [Meedwell](https://github.com/Kamsiob/meedwell): 111 field
recordings, 19 hours, matched to a common bed level so they sit together without
one being noticeably louder than the next.

This repository holds the **manifest, the credits and the tooling**. The audio
itself is published as release assets, never as tracked files.

---

## The licensing, plainly

**The recordings are not covered by Meedwell's AGPL-3.0 licence, and this
repository does not carry a single licence that covers everything in it.**

Each recording keeps the licence its original recordist chose. Those licences
differ from one file to the next, and they are listed per file in
[`ATTRIBUTION.md`](ATTRIBUTION.md) and in `manifest.json`.

| What | Licence |
|---|---|
| The recordings | Per file. See `ATTRIBUTION.md`. Currently 90 CC0 1.0, 19 CC BY 4.0, 2 CC BY 3.0 |
| The tooling in `tools/` | AGPL-3.0-only, in [`LICENSE-TOOLING.txt`](LICENSE-TOOLING.txt), which covers the tooling and nothing else |
| `manifest.json` and `ATTRIBUTION.md` | CC0 1.0. They are facts about other people's work |

Every recording in this library was **trimmed to its longest clean section,
level matched with a single static gain, and re-encoded to Opus**. That
modification statement is a condition of CC BY 4.0, not a courtesy, and it
appears against every file.

**No recording in this library carries a non-commercial or no-derivatives
restriction.** Two CC BY-NC files were considered and deliberately left out, so
nothing here constrains what Meedwell may become.

### Nine recordings carry conditions beyond their licence

These are reproduced word for word in `ATTRIBUTION.md` and in each manifest
entry's `attribution.extra_conditions`, and the app surfaces them. Two are worth
naming here because they are easy to get wrong:

- **445956** was **recorded by Martin Scaiff** and uploaded by Yarmonics. Both
  are credited. Crediting only the uploader would be wrong.
- **441206** and **803886** by kevp888 ask for the credit
  `kevp888 or Kevin Luce, and www.freesound.org`.

---

## What is in the library

| | |
|---|---|
| Files | 111 Ogg Opus, 48 kHz stereo, without exception |
| Duration | 19.0 hours. 3.5 minutes to 112.6 minutes, median 6.9 minutes |
| Size | 539 MiB total |
| Level | Matched to a −43.5 dB ambience bed, −2.0 dBTP ceiling |
| Groups | Nine, from water and weather through to mechanical and steady |

Sources are Freesound. Every recording was measured before it was accepted:
files with genuine clipping, with bit-identical stereo channels, or whose noise
floor would have risen audibly under the playback gain the library needs were
held back rather than shipped.

## How the app uses it

Three sizes, so nobody downloads more than they meant to:

- **One recording**, 3 to 6 MiB. The common case.
- **One group pack**, from 20 MiB to 142 MiB.
- **Everything**, 540 MiB, fetched as nine packs in sequence so a failure costs
  one pack rather than the lot.

Three recordings, about 11 MiB, ship inside the app so Surroundings works the
moment it is installed, with no network call and no empty screen.

`manifest.json` carries a SHA-256 for every file and every pack. The app verifies
it before installing anything and discards on mismatch.

**Playing this library correctly needs more than a decoder.** The requirements
are in [`REQUIREMENTS.md`](REQUIREMENTS.md), and two of them are not optional: a
2 to 3 second power-preserving crossfade at the loop point, and up to +18 dB of
playback gain with a limiter above unity. Skip either and the library either
clicks once a loop or is too quiet to use.

## Why the audio is not in git

Git stores every version of every file forever, and 540 MiB of audio would make
this repository unclonable in a year. Git LFS is the usual answer and is the
wrong one here: it is metered at 1 GiB of bandwidth a month, which an app
fetching packs would exhaust within days.

Release assets have no bandwidth limit and allow 2 GiB per file. So the audio
lives there, and `.gitignore` blocks every audio and archive extension so a
future commit cannot undo this by accident.

## Updating the library

`tools/publish.sh` does the whole thing: verifies attribution completeness,
refuses to continue if any field is missing, creates the release, uploads every
asset, then downloads each one back and re-checks its SHA-256 against the
manifest. An upload that silently truncated is worse than one that failed, so
the verification is not optional and not a separate step somebody might skip.

---

Not affiliated with or endorsed by Freesound or by any of the recordists.
