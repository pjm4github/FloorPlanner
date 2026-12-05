# 0421 — ruling: where the soundscape clips come from. Amends 0420 R5–R10. GREEN to fetch for audition; the clips enter the library only on Patrick's pick.

2026-12-05 (15:45 local), reviewer session. 0420 R6 said the clip-source list
was not in what Patrick pasted and that Code must not guess one. He has now
supplied it (the other session's notes, 2026-12-05). This ruling adopts it,
with limits. **0420 stands in everything not named here.** Checked for this:
`_gen_assets.py`, `.gitignore`, the remote (`github.com/pjm4github/FloorPlanner`).
I fetched nothing and verified no licence.

## 1. His sound list, and how each is treated

| Sound | Treatment | Stage | Look for |
|---|---|---|---|
| Dishwasher | positioned loop | S1 | a steady wash phase |
| Clothes washer | positioned loop | S1 | agitate (spin is a second clip, later) |
| Clothes dryer | positioned loop | S1 | close and dry |
| Idling car | positioned loop | S1 | exterior, not in-cabin |
| Lawn mower | positioned loop | S1 | **close** — the engine supplies the distance |
| Crackling fire | positioned loop | S1 | indoor; no outdoor background |
| TV / radio | positioned loop | S1 | R4 below |
| Light wind in the grass | bed | S1 | no microphone rumble |
| Morning bird chorus | bed | S1 | |
| Crickets | bed | S3 | swaps with the birds by day and night (0418 sky) |
| Distant thunder | one-shots, 3 to 5 | S3 | |
| People chattering | bed or positioned, undecided | S3 | indistinct ("walla"), not intelligible |
| Random laughs, children playing | one-shots, 3 to 5 each | S3 | |

S1 beds are wind and birds, always on. The S3 rows are recorded, not ordered.

## 2. The rules

- **R1 Source: Freesound, through its API**, by a committed tool
  (`tools/fetch_sounds.py`). Other sites only on Patrick's word, clip by clip.
- **R2 Licence: CC0 only.** The note says every sound on the list is on
  Freesound under CC0. **That is a claim, not a finding.** The tool filters
  on the licence and writes the licence the API returned, per clip, into the
  manifest row with the clip id, author and URL. No row, no clip.
  **Not allowed in the repository:** anything non-commercial (most
  Xeno-canto, the BBC archive, ESC-50), Sonniss, any dataset from the note's
  second list. CC-BY needs his word and an attribution file. If a sound has
  no usable CC0 clip, report it; do not widen the licence.
- **R3 The API key is Patrick's and is never committed.** Read from an
  environment variable; the tool refuses to run without it and never prints
  it. **Code checks the Freesound API terms before the first call** and
  reports two things: whether the original WAV/FLAC can be downloaded with a
  plain key or needs a signed-in (OAuth) flow, and whether the terms allow a
  scripted fetch at this scale. If only compressed previews are reachable,
  stop and report — the note warns that MP3 padding clicks at a loop point,
  and I do not want that argued away.
- **R4 TV / radio: no broadcast audio, ever.** CC0 speech, band-passed to
  about 300 Hz – 4 kHz by the prep tool so it reads as a small speaker.
- **R5 Format.** Fetch WAV or FLAC at 44.1 or 48 kHz. Loop sources at least
  30 s before preparation. The prep tool of 0420 R7 converts to the library's
  one format, folds sources to mono, and makes the seam.
- **R6 Two steps, and his ear between them.**
  *Fetch for audition* — up to three candidates per S1 sound into a
  gitignored folder, with a list (sound, file, length, licence, URL).
  Nothing committed. **GREEN.**
  *Into the library* — only the clip he picks per sound is prepared and
  committed under `assets/sounds/`. That rides 0420's branch and its AMBER
  check.
- **R7 `assets/` stays generated.** CLAUDE.md: everything under `assets/` is
  made by `_gen_assets.py`, never by hand. For sounds the generator is the
  prep tool: picked original (kept outside `assets/`, hash in the manifest)
  in, library clip out, reproducibly. Code says where the originals live so
  a re-run does not need the network, and amends the CLAUDE.md line in the
  same commit.
- **R8 The engine does not wait.** 0420 is built and tested on generated
  placeholders. The picked clips replace them through the manifest, with no
  code change. If his audition is not done when the build is, 0420's ear
  check runs on placeholders and he says so.
- **R9 Size.** 0420 R8's 25 MB stop holds for the library. Report the
  originals' bytes separately.

## 3. Receipts

1. R3's two answers, with the lines of the Freesound terms they rest on.
2. The audition list. For each S1 sound: how many CC0 candidates were found,
   and any sound with none.
3. After the pick: the manifest rows, and a test that every library clip has
   a row whose licence is CC0 and whose original hash matches.
4. The prep tool run twice gives the same bytes.
5. `git status` showing the audition folder and the key are untracked.

## 4. Patrick's part (one sitting)

1. Put the Freesound key in the environment variable Code names.
2. Play the audition folder; pick one per sound, or say "none of these" and
   Code fetches again with different terms.
