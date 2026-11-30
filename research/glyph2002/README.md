# Research record: decoding the 2002 guide's Type3 bitmap glyphs

These are the exploratory scripts, kept as they ran, that produced `data/ccli/glyph2002_glyphs.json` (bitmap hash →
character, font, raster size, IoU, runner-up; the five corrections with their evidence). They are not part of the
build; `src/font_decomposition/` is. In order:

- `review_match.py`, `review_rerank2.py`, `review_chamfer.py`, `match.py`, `rerank*.py`, `chamfer.py`: the first
  (notes) pass, Ming candidates, then DFKaiShu-W5 at 75 px/em (`pixtest.py`, `exact*.py`: exactness tests).
- `patch_geom.py`, `decode_all.py`: per-glyph raster size ((W / a) × (1 / FontMatrix)) and the generalised decoder
  over MingLiU 3.21 / DFKaiShu-W5 / Times New Roman.
- `decode_bold.py`, `merge.py`: the bold-heading pass (overstrike) and the merge into the glyph map.
- `bold_*.py`, `emb_test.py`, `tnr_weight.py`: font choices for the Typst rebuild (synthetic-bold stroke width;
  p. 98's embedded fonts; Times New Roman weight of the heading Latin).

Paths in them point at the session scratchpad where they ran; inputs are the files in `inputs.lock.json`.
