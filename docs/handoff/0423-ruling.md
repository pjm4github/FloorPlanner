# 0423 — ruling: the sound picker. A dialog that lists each sound, plays CC0 candidates, and downloads the one the user selects. AMBER. Replaces 0421 R6; amends 0421 R7, R8.

2026-12-05 (16:00 local), reviewer session. Read for this: 0414-report
(`geocode.py`, the opt-in online lookup), `config.py` (the user-level
settings store that already remembers an API key), `requirements.txt`
(numpy is already a dependency).

## 1. What Patrick asked, 2026-12-05

*"Lets add a helper function/ wizard that lets the user select the sound item
for each layer ... providing a list of sound items (e.g. crickets) that will
then present the CC0 file (from a browser list?) to the user with a PLAY
button. When the user selects play, the sound is played, then the user can
select select and that sound is downloaded for local use."*

His "(from a browser list?)" is a question. **Answer: a list inside the
app, not a web browser.** Each candidate carries a link that opens its
Freesound page in his browser, for the licence and the author.

## 2. What this changes in 0421

- **0421 R6 is replaced.** No audition folder, no pick by message. The picker
  is how a clip is chosen.
- **"For local use" is taken at its word: a picked clip lives on the user's
  machine, not in the repository.** `assets/sounds/` holds only the generated
  placeholders and the manifest. So 0421 R7's CLAUDE.md amendment is not
  needed, and 0421 R8 becomes: a picked clip overrides its placeholder.
  **If Patrick wants his picks committed as the shipped defaults, he says so;
  that is a separate step under 0421 R2.**
- 0421 R1–R5 stand: Freesound, CC0 only, the key never committed, no
  broadcast audio, the format rules.

## 3. The rules

**The dialog**

- **R1 One command**, in the menus (Code proposes where), open with or
  without a 3D view. Left: every row of 0421 §1's table, each showing
  "placeholder" or the picked clip's name. Right: the candidates for the
  chosen row — name, length, author, licence, link. Buttons: Play / Stop,
  Select, Use placeholder.
- **R2 The search terms are prefilled per row** from the notes (0421 §1,
  "look for") and editable, with a Search button. Nothing is sent until he
  presses Search. As 0414: opt-in, only the search terms leave the machine.
- **R3 CC0 is not a choice in the dialog.** The licence filter is fixed in
  the request, and a result whose returned licence is not CC0 is dropped
  before it is listed. Receipt 3.
- **R4 Play streams the preview.** The preview is compressed; the dialog
  says "preview". Play uses plain stereo playback, not the spatial engine,
  and stops when the dialog closes or another clip plays.
- **R5 Select downloads the original**, prepares it (0420 R7's tool, now a
  function both the tool and the dialog call: one format, mono for sources,
  the loop seam, the band-pass for the TV row) and writes the manifest row
  (clip id, author, URL, licence as returned, hash of the original).
  **0421 R3's question decides whether this is possible with a plain key.**
  If the original needs a signed-in flow, Code stops and reports the options
  before building one. It does not quietly keep the preview as the clip.
- **R6 Loop rows take one clip. One-shot rows take up to five.** The S3 rows
  are listed and can be picked now; they are stored and unused until S3 is
  ruled.
- **R7 The network never holds the window.** Search, preview and download
  run off the UI thread, each can be cancelled, and every failure (no key,
  no network, no result, a bad file) is one line in the dialog. Never an
  abort; a failed download leaves the previous clip in place.

**Where things live**

- **R8 The user's sound library is a user-level folder**, beside the app's
  other user data (`config.py`). Never in the repository, never in a plan,
  never in a scenario. Lookup order: the user's pick, then the placeholder.
  The soundscape reads it at the next capture; no restart.
- **R9 The key** is entered once in the dialog and kept in the same
  user-level store that already holds an API key (`config.py`). The 0421 R3
  environment variable still works for the tool. Never logged, never shown
  after entry.
- **R10 No new dependency without a report.** Decoding and resampling use
  what is installed (QtMultimedia, numpy, the standard library). If that
  cannot decode an original, say which and why.

## 4. Order

After 0420 merges; this rides the manifest and library that 0420 makes.
**0421 R3's terms check comes first of all** and is extended by one question:
do the Freesound terms allow a desktop app in which each user enters their
own key. If not, stop.

## 5. Receipts

1. The terms answers (0421 receipt 1, plus §4's question), with the lines.
2. The dialog on a fake API: search, list, select, manifest row, the picked
   clip overriding the placeholder, Use placeholder restoring it.
3. R3: a fake result with a non-CC0 licence is not listed and cannot be
   selected.
4. R7: each failure shown as its one line; a cancelled download leaves no
   partial file.
5. The same original prepared by the tool and by the dialog gives the same
   bytes.
6. **The gate touches no network and no audio device.** Name what
   guarantees it.
7. `git status` after a full pick session: nothing new in the repository.

## 6. Tier and Patrick's checks (one sitting, with 0420's)

AMBER — a new command, a network call, files written on his machine. Branch;
gate; report at the next free number; stop. Opus for the dialog, download
and preparation; Sonnet for the tests.

1. Open the picker, enter the key, choose Crickets, Search: a list appears.
2. Play two candidates; Stop works; the link opens the clip's page.
3. Select one: it downloads, and the row shows its name.
4. Pick a dishwasher clip, click into a camera view: the dishwasher is the
   new clip, and it loops without a click at the seam.
5. Pull the network cable, Search: one line, no hang.
6. Use placeholder on a row: the placeholder is back.
