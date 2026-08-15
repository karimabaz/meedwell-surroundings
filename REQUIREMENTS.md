# Surroundings ambience library — requirements for the app

This document states what the app **must** do to play this library correctly.

These are not preferences. They are constraints the audio itself imposes, arrived
at by measuring 131 field recordings and shipping 111 of them. Every requirement
below exists because ignoring it produces a specific, audible failure. If the app
is built without them, they will be rediscovered as bugs, and several of them are
the kind that get misdiagnosed as codec or hardware problems.

No prior knowledge of how the library was built is assumed.

---

## What the library is

| | |
|---|---|
| Format | Ogg Opus, **48 kHz, stereo**, every file without exception |
| Files | **111 shipped** in `final/`, 19.0 hours, 539 MiB |
| Bitrate | ~51–107 kbps VBR (64 kbps target; 96 kbps for the 16 files whose source was MP3) |
| Duration | 3.5 min to 112.6 min, median 6.9 min |
| Level | Targeted at a **−43.5 dB ambience bed**, ceiling **−2.0 dBTP** |
| Layout | `final/<NN_group>/<original filename>.opus`, plus `manifest.json` |
| Licences | 90 CC0, 20 CC BY 4.0, 2 CC BY 3.0, **2 CC BY-NC 4.0** |

Every file is described by an entry in `manifest.json` (schema version 1). Read
level, duration and loop data from the manifest rather than probing the files.

---

## R1 — A 2 to 3 second loop crossfade is mandatory

**Requirement.** When a file loops, the app must crossfade from its end into its
beginning over 2 to 3 seconds. Playing a file to its last sample and restarting
from its first is not supported.

**Why.** Each file has only a **50 ms** fade at each edge — just enough to prevent
a click if a file is auditioned standalone. That is deliberate. These recordings
loop for hours, and a longer fade would dip audibly toward silence at every loop
point, producing exactly the periodicity the library exists to avoid. The
consequence is that a file sits at essentially **full level 50 ms from each
edge**, so a hard cut from end to start joins two unrelated points in a waveform
and will click.

The crossfade must be **power-preserving**, not linear. Successive loops of
ambience are uncorrelated signals, so a linear (equal-gain) crossfade dips about
3 dB in the middle and is heard as a dip once per loop. Use equal-power weights:

```
outgoing = cos(t · π/2)      incoming = sin(t · π/2)      t: 0 → 1
```

because `cos²+sin²=1` holds the summed power constant. This was verified on 60
files: with these curves the level through the crossfade lands within 3 dB of the
power average of its two ends, and there are **zero clicks**.

The 50 ms edge fades sit where the crossfade weight is already near zero, so they
cause no additional dip. They do not need compensating for.

---

## R2 — Playback gain of 0 to +18 dB, with a true-peak limiter above unity

**Requirement.** The app must be able to apply up to **+18 dB** of makeup gain,
with a true-peak limiter engaging only above unity gain.

**Why the range is 18 dB and not a rounder number.** The library is level-matched
to a **-43.5 dB bed level** with a **-2.0 dBTP** ceiling. Most files reach that
target exactly, but some cannot: a recording whose transients are loud runs out of
headroom before its average reaches target, so it is encoded quieter and needs
makeup at playback.

The size of that makeup is set by the material, not by preference. Field
recordings here reach crest factors of 49 dB -- a close-miked fireplace whose
crackles sit 44 dB above its own average. Squashing those peaks would let the
average rise, but **no dynamic range compression is applied to any file** (see
R6), so the gain has to come at playback instead.

**The real limit is the recording's noise floor, not the gain figure.** Boosting
does not change the ratio between content and noise: a clean quiet recording
stays clean when amplified, and a hissy one was always hissy. Files were therefore
admitted by measuring the character of their quiet passages, not by a round
number. The largest makeup any shipped file needs is
**16.89 dB**; one recording needing 18.52 dB was held back because its
own floor would have come up with it.

`makeup_gain_needed_db` in each manifest entry is the exact figure for that file,
measured on the encoded audio. `needs_high_makeup` marks anything above 12 dB, so
the app can bias its default volume upward for those without the user reaching for
the slider.

The -2 dBTP ceiling exists precisely so this headroom is available. Attenuation
alone is **not sufficient**: a volume control that only scales down from file
level cannot make this library loud enough.

---

## R3 — Loop-point level compensation from `head_level_db` and `tail_level_db`

**Requirement.** At the loop point, the app should compensate for the level
difference between a file's end and its beginning, using the two values recorded
in every manifest entry:

```json
"loop": {
  "head_level_db": -48.86,
  "tail_level_db": -61.77,
  "head_tail_mismatch_db": 12.91,
  "within_3db": false
}
```

Ramp the playback gain by `head_level_db − tail_level_db` across the crossfade so
the incoming loop arrives at the level the outgoing one left.

**Why.** A crossfade smooths the *join*; it cannot hide a *level difference*
across it. Where a file's last seconds sit 13 dB below its first seconds, every
loop drops 13 dB and climbs back over the following minutes. That is a
once-per-file level modulation — audible periodicity, the failure mode the library
exists to avoid — and it is not fixed by any crossfade.

Trim boundaries were re-chosen to minimise this wherever possible: 78 files were
re-trimmed at a total cost of 21.7 minutes, bringing the library from 60/130 files
matched within 3 dB to **92/104 of the shipped set**. What remains cannot be fixed by trimming
without breaching the 3:30 minimum length or cutting more than 20% of a file.

**14 shipped files exceed 3 dB and need this compensation.** None
exceeds 7 dB: files above 8 dB were removed from the shipped set entirely, because
at that size the compensating gain ramp is itself an audible event.

| Mismatch | Category | File |
|---|---|---|
| 6.85 dB | 3 | `614204__nyoz__tropical-rain-heavy-with-dripping-on-con` |
| 5.56 dB | 15 | `451743__richwise__tropical-island.mp3` |
| 5.53 dB | 25 | `447818__courter__crackeling-fireplace.mp3` |
| 5.23 dB | 36 | `338101__splicesound__bar-restaurant-closing-chatter-gl` |
| 4.70 dB | 29 | `573080__squashy555__dawn-chorus-birdsong.wav` |
| 4.58 dB | 20 | `83030__mspogge__river_shannon_091109.aiff` |
| 4.52 dB | 29 | `745273__samsterbirdies__bird-ambience-coniferous-fores` |
| 4.51 dB | 15 | `441206__kevp888__voc_161102-1190_ph_beach.wav` |
| 4.00 dB | 33 | `770433__naotokui__cafe-ambience-in-seoul.mp3` |
| 3.57 dB | 11 | `328293__felixblume__forest-at-night-crickets-cicadas-a` |
| 3.42 dB | 41 | `751841__chromakei__2024-02-29-binaural-tokyo-kyushu-fe` |
| 3.11 dB | 24 | `554933__soundconvincer__quiet_snow_forest.wav` |
| 3.07 dB | 30 | `347037__kvgarlic__openfield441versionsummerbirdsinsect` |
| 3.02 dB | 10 | `346226__chrisfopfilms__rainforest.wav` |

The remaining 101 shipped files are within 3 dB. Applying the compensation
uniformly is still simplest and costs nothing — the values are present for every
file.

---

## R4 — Anchor to measured duration, never to requested duration

**Requirement.** Any tool that trims, fades, splices or otherwise positions
something relative to the end of one of these files must anchor to the file's
**measured** duration, obtained by decoding or probing it. Never to a duration
that was requested, computed, or copied from metadata.

**Why.** This caused a real defect in the build, and it was silent.

Opus encodes in fixed frames and pads or truncates to a frame boundary. Asking
ffmpeg for a precise duration with `-t` returns, in practice, anywhere from
**46 ms less** to **7 ms more** audio than requested. The distribution here had a
median of +6 ms.

The build originally placed each file's 50 ms fade-out at
`requested_duration − 50 ms`. For files where the encoder returned ~40 ms less
audio than requested, that position fell **past the end of the file** and the fade
never rendered. **16 files ended abruptly at full level with no fade-out at all.**
One of them, `333221`, held a flat −40 to −47 dB right through its final 300 ms
with no ramp of any kind.

Nothing failed. No error was raised. The files encoded, verified against duration
and loudness tolerances, and passed. The defect was only found by decoding each
finished file and measuring its own final 50 ms in isolation, with no reference to
what had been requested.

The fix was to anchor the fade to the duration the encoder actually produced.
Missing tail fades went **16 → 0**.

The general lesson, which applies to any future tooling: **a requested duration is
a request, not a fact.** If code positions an edge relative to the end of an Opus
file, it must measure that end.

---

## R5 — Verify SHA-256 before installing

**Requirement.** Every manifest entry carries a `sha256` of the exact file bytes.
The app must verify it after download and refuse to install on mismatch.

**Why.** The library ships as GitHub release assets, and partial or corrupted
downloads otherwise present as audio glitches that are indistinguishable from
decoder bugs. The hashes were re-derived from disk after the final build and all
130 entries (82 shipped, 48 held) verified.

---

## R6 — Do not re-normalise, re-compress, or re-encode

**Requirement.** Play these files as they are. Do not apply loudness
normalisation, dynamic range compression, limiting below unity gain, or
transcoding.

**Why, in three parts.**

**Do not compress.** No dynamic range compression was applied to any file at any
point in the build, by construction rather than by configuration — the gain stage
is a single static multiplication with no code path that could reduce dynamic
range. A thunderstorm needs its thunder louder than its rain; a fireplace needs
its crackles above its hiss. That dynamic range is the point of the material.
Compressing it at playback throws away what the whole pipeline was built to
preserve.

**Do not normalise by LUFS.** Integrated loudness is the wrong measure for this
material and will make it *less* consistent, not more. R128's gating is dominated
by rare loud events: on one recording here, a single 25 ms full-scale click
carried more total energy than the entire remaining nine minutes of ambience, so
the integrated figure described the click rather than the recording. Two files
matched on integrated LUFS — one at 44 dB crest, one at 12 dB — sit at completely
different audible bed levels. The library is matched on **bed level** (median
per-100 ms RMS through a 20 Hz high-pass, excluding windows more than 6 dB above
the median) precisely because that is what a listener perceives during a two-hour
playback. Re-normalising by LUFS would undo it.

**Do not transcode.** Opus at these rates is already lossy; 11 files were
additionally sourced from MP3 and are marked `"source_lossy": true` so they can be
prioritised for replacement. Re-encoding compounds the loss. Untouched masters
exist for every file if a different bitrate or trim is ever needed.

---

## R7 — Attribution must be displayed

**Requirement.** The app must show a credits screen carrying, for every file, the
recordist's name, a link to the original sound page, the licence name with a link
to its text, and a statement that the recording was modified. `ATTRIBUTION.md`
ships as a ready-made version of exactly this.

**Why.** 13 files are CC BY, where attribution is a licence condition, not a
courtesy. Every file was trimmed, level-matched and re-encoded, so the
"modified" statement is required too. CC0 files are credited as well; that is not
required but it is right.

**Two files are CC BY-NC 4.0** and carry a commercial-use restriction:

- `678958__kevinsonger__rain-on-a-cabin-tin-roof` — NC only
- `680621__philip_goddard__continuous-rain-by-night-exeter-city-centre` — must
  credit "Philip Goddard" by name with a link, and not for materially
  profit-making projects

If the app is ever monetised, these two must be removed or relicensed. **10 files
carry extra conditions beyond their licence**, listed in each manifest entry's
`attribution.extra_conditions`; the app should surface them. One is easy to miss:
`445956` was recorded by **Martin Scaiff** and uploaded by Yarmonics, and both
need naming.

---

## R8 — Things the app cannot infer from the files

**4 files have no category.** They live in `final/00_unsorted/` with
`"category_number": null`. Give them a home in the UI or filter them out; do not
assume every file has a category.

**Length varies by more than 30×**, from 3.5 minutes to 113 minutes. Do not assume
uniform durations for buffering, seeking or progress display. The longest file is
54 MB.

**Every file is 48 kHz stereo.** Opus works internally at 48 kHz, so no file
carries its source rate (sources ranged 44.1–192 kHz). Nothing needs resampling.

**Some sources were mono in a stereo container** — bit-identical channels — and
were excluded from the shipped set for that reason, since stereo width is most of
what makes a recording read as a place. If the app ever ingests new material,
check the channel difference: a level at the −140 dB floor means mono, whatever
the container says.

**Peaks reaching full scale in a source are usually not damage.** Several files
here touch 0 dBFS with only 2–6 samples and no flat-topping; that is mastering
headroom, and after gain reduction to a −43.5 dB bed those samples sit nowhere
near full scale. Genuine clipping means *flat-topped* waveforms — a non-zero flat
factor with many pinned samples — and those files were held out of the shipped
set. Do not treat a full-scale sample as a defect on its own.

**DC offset was removed from 5 files** where it was non-trivial (up to −42 dBFS,
which on one file was almost exactly its apparent bed level and made the level
measurement meaningless). Outputs are DC-free. If new material is added, measure
DC before measuring level, or the level figure will describe the offset.

---

## Summary checklist

| | Requirement | Failure if ignored |
|---|---|---|
| R1 | 2–3 s power-preserving loop crossfade | Click at every loop point |
| R2 | 0 to +18 dB gain, limiter above unity | Library unusably quiet standalone |
| R3 | Loop compensation from head/tail levels | Level drift once per loop on 14 files |
| R4 | Anchor to measured, not requested, duration | Silently misplaced edges |
| R5 | Verify SHA-256 before install | Corruption presenting as audio bugs |
| R6 | No re-normalising, compressing or transcoding | Destroys the dynamics and the level matching |
| R7 | Display attribution; honour NC on 2 files | Licence breach |
| R8 | Handle null categories, 20× length range | Crashes and layout bugs |
