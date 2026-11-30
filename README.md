# glyph-pdf

From `glyph.pdf` (https://www.ccli.gov.hk/doc/glyph.pdf: the Hong Kong government's 2002 《香港電腦漢字楷體／宋體字形參考指引》,
98 pages; p. 98 a 2005 appendix) to `glyph-2026.pdf`, with a chain of custody: every change is recorded with its evidence
and can be re-checked.

| Stage | Output (`build/`) | What changes |
|---|---|---|
| 0 | `inputs/glyph.pdf` | the original: Distiller 5 Type3 bitmap text, 12 scanned pages |
| 1 | `glyph-2002-accessible.pdf` | the same pages, text as real text in the fonts it was printed in; the 12 scans replaced by their born-digital sources (Song_Guide.pdf with the fonts it names embedded) |
| 2 | `glyph-2002-modern-fonts.pdf` | stage 1 in the current DynaFont releases, in place; the scanned pages re-set from their sources, fonts migrated |
| 3 | `glyph-2026.pdf` | the same data on the original's pages (98, numbered as printed), a new presentation: headings, bookmarks, tables, regular tracking, current HK-standard fonts; the guides as structured text from their sources |

`build/custody/CHAIN_OF_CUSTODY.md` (and `custody.json`) records every input's SHA-256, the code's git commit, and the
checks for each link.

## Layout

- `src/glyph_pdf/`: `extract` (tables from the text layer), `typeset` (stages 1, 2), `embed` (Song_Guide.pdf
  with its named fonts embedded, for stage 1), `restructure` (stage 3), `custody`, `inputs` (the lock), `build` (all of it).
- `decisions/guide_pictures.json`: pictures in the Kai guide that stand for a character (its font lacks 港), with evidence.
- `decisions/glyph2002_glyphs.json`: how each of the 791 Type3 glyph bitmaps reads (font, raster size, IoU, runner-up;
  reviewed corrections with their evidence). Reviewed data, committed.
- `research/`: the exploratory scripts that produced the decisions and chose fonts; a record, not part of the build.
- `scripts/`: `compare.py` / `crop.py` (original vs a rebuild, by eye).
- `inputs.lock.json`: every file used but not contained here (incl. `Kai_Guide.pdf` / `Song_Guide.pdf`, the
  born-digital sources of glyph.pdf's scanned pp. 7-12 / 53-58, archived from glyph.iso10646hk.net): name, where it came
  from (`url` when public), the outputs that need it (`stages`), SHA-256. Every input, fonts included, is read from
  `inputs/` (a file or a link); builds refuse a mismatch. Stages 1 and 2 see only their own fonts (links in
  `build/typst-fonts/`), never system or Typst's built-in ones. glyph-2026 may use any font: its stacks name the inputs
  first, then fallbacks (Hong Kong forms before Taiwan forms), so its fonts are optional inputs (`optional`).

## Build

Needs `uv`, `typst` (0.15) on PATH, and the inputs.

    uv run python -m glyph_pdf.fetch         # download the public inputs; offer to link installed fonts into inputs/
    uv run python -m glyph_pdf.inputs        # check the inputs against the lock
    uv run python -m glyph_pdf.build         # all stages and the custody record
    uv run python -m glyph_pdf.build --only 3     # glyph-2026.pdf alone: needs fewer inputs (see "stages")

Builds are reproducible: the PDFs' creation date is the code's commit time (or `SOURCE_DATE_EPOCH`), and
nothing else reads the clock, so a commit and its inputs rebuild byte-identical outputs.

Fonts and the guide's pictures are embedded in the outputs: for analysis, not for redistribution.
