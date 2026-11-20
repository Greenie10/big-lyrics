# Larger, bolder Alto lyrics

`enlarge_alto_lyrics.py` saves a separate PDF with taller, darker Alto lyrics.
The original PDF is never overwritten. The notation, other voice parts, original
letter shapes, and horizontal syllable positions are preserved.

## Setup (once)

In Terminal, change to this folder, then run:

```sh
python3 -m venv .lyrics-venv
.lyrics-venv/bin/python -m pip install -r requirements.txt
```

## Use

### Double-click shortcut for choosing a score (macOS)

Double-click `enlarge-lyrics.command` in Finder, then choose an **original
score PDF** in the file picker. No Terminal typing is needed. A Terminal window
opens to show progress and any errors.

You can also launch the same picker from this folder:

```sh
./enlarge-lyrics.command
```

It automatically uses the local Python environment, creates a new
yellow-highlighted PDF **beside the selected score**, and opens it in Preview.
Output filenames use Initial Capitals for the score's name and include the date and time; a numbered suffix prevents
collisions if you run it again within the same second. Existing PDFs are never
overwritten. Cancelling the picker exits without creating anything.
On success, Finder also reveals the new PDF. If processing fails, an alert
directs you to the error details in Terminal; an unsupported layout may stop
processing before any revised PDF is created.

Choose a file using the picker, rather than dropping it onto the launcher.
Other scores must meet the layout requirements under Supported scores below;
scanned PDFs are not supported.

The launcher makes lyrics 50% taller, bolder, and 5% wider. Each extracted word
or syllable widens around its original centre, preserving its note alignment.
For the preferred original-width rendering, run:

```sh
./enlarge-lyrics.command --width 1
```

### Direct use for this or another score

Always start with the **original score**, not an already enlarged copy:

```sh
.lyrics-venv/bin/python enlarge_alto_lyrics.py "Santa Claus is Coming to Town.pdf"
```

This creates `Santa Claus is Coming to Town - Alto Lyrics Extra Large.pdf`.
The default makes letters **50% taller than the original** and thickens them.
It preserves their width to keep dense syllables from colliding or drifting
away from the notes. This is vertical enlargement, not a uniform font-size increase.
The top of each lyric line stays in place; extra height extends downwards.

For another score, replace the input filename. To change the enlargement:

```sh
.lyrics-venv/bin/python enlarge_alto_lyrics.py "another score.pdf" \
  --height 1.7 --weight 0.22 -o "another score - large alto lyrics.pdf"
```

- `--height`: 1 to 2, relative to the original; default 1.5.
- `--width`: 1 to 1.25; default 1 for direct Python use, 1.05 in the launcher.
  Height, baseline, and word centres are unchanged by this option.
- `--weight`: 0 to 0.5 points of horizontal thickening; default 0.22.
- `--label Alto --label A.`: staff labels to match (these are the defaults).
- `--expected-lines 15`: optional check against a known lyric-line count.
- `--lyric-offsets MIN MAX`: baseline search range below staff labels in PDF
  points; default `18 40`. Use only after checking the score's layout.
- `--highlight`: add a continuous pale bright-yellow highlighter band behind
  each whole lyric line, including gaps between words. It is embedded page
  content, so it displays and prints without enabling PDF annotations.
- `--page-number-size 32`: enlarge page numbers to 32-point text. Set to 0 to
  leave them unchanged.
- `--bar-number-size 32`: enlarge the measure/bar numbers at the top of the
  staves to 32-point text. Set to 0 to leave them unchanged.
- `--bar-number-color pink`: recolour bar numbers in pink; accepts named
  colours, hex values such as `#ff80c0`, or `r,g,b` values.

The defaults already use the larger page and bar numbers requested for rehearsal copies:

```sh
./enlarge-lyrics.command --page-number-size 48 --bar-number-size 48 \
  --bar-number-color pink
```
- Existing output files are not overwritten; choose a different output filename.

For the enlarged, bold, yellow-highlighted version:

```sh
.lyrics-venv/bin/python enlarge_alto_lyrics.py "Santa Claus is Coming to Town.pdf" \
  --highlight
```

This creates `Santa Claus is Coming to Town - Alto Lyrics Extra Large Highlighted.pdf`.

## Supported scores and checks

This is a reusable version of the process used for this score, **not a universal
music-layout detector**. It supports selectable-text/vector PDFs with a separately
labelled Alto staff in each system. It looks for a lyric baseline 18 to 40 PDF
points below each staff-label baseline. A labelled staff with no lyrics in that
area is skipped. Scans, shared staves, missing repeated labels, unusual spacing,
or unfamiliar music fonts may need manual adaptation. An error is reported if
there are no matches or a labelled row is ambiguous.
Opus, Bravura, Maestro, Helsinki, and fonts with "music" in their names are
excluded from lyric detection so low notes are not mistaken for extra lyric lines.
A successful run does not prove that unlabelled systems were found.

### Baby, It's Cold Outside (amended score)

This score has a `(Drums)` direction inside the default search range. After
checking its layout, use `--lyric-offsets 22 32` to select the main lyric lines
without enlarging that direction:

```sh
./enlarge-lyrics.command --lyric-offsets 22 32 --expected-lines 21
```

Select a corrected original: on page 6, the amended PDF places the `’ll` of
`you’ll` below the lyric baseline. Move that fragment beside `you` first.
Narrowing the search range alone would leave the misplaced fragment unchanged;
it does not repair the source layout.

**Visually check all pages before sharing or printing.** Larger lyrics can run
into the next staff in tightly spaced scores. Increase the height gradually;
for much larger, uniformly scaled type, the music needs reflowing from its
original notation source, or a larger paper size.

The script uses white-backed vector overlays, intended for black-on-white scores.
It does not rasterize the music or replace the original font. Covered original
text remains in the PDF, so this is a visual/print adaptation, not a tagged,
screen-reader-accessible PDF; text extraction can include repeated lyrics.
On pages with white fills or images behind lyrics, copied lyrics use Multiply
blending so opaque backgrounds cannot erase the continuous highlight band or
the overlapping boldening strokes. Original vector content is retained.

## Tests

```sh
.lyrics-venv/bin/python -m unittest -v test_enlarge_alto_lyrics.py
```
