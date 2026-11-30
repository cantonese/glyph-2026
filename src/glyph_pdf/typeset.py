"""The 2002 guide (glyph.pdf) rebuilt in Typst as glyph2002-2026.pdf: same page sizes, every glyph,
rule and picture at its original position, the text set in the fonts it was printed in; the 12 scanned pages replaced by their
born-digital sources (Kai_Guide.pdf, Song_Guide.pdf), spliced in as vector pages.

Text. Pages other than 98 carry their Chinese and Latin text as Type3 bitmap fonts (Acrobat Distiller 5 rasterised
the Windows TrueType fonts at 600 dpi); each glyph decodes through decisions/glyph2002_glyphs.json (bitmap hash ->
character, with the font it was matched in). A Type3 font takes the family most of its glyphs were matched in:

    MingLiU (細明體; body, headings)          -> MingLiU 3.21 (inputs/mingliu.ttc; pixel-exact on the body text)
    DFKai-SB (標楷體; the notes, Kai table heads) -> DFKai-SB 3.00 (inputs/kaiu.ttf; IoU ~0.93 - its outlines,
                                                 metrics and hinting are byte-identical to 5.00's, so the gap is not
                                                 the release - most likely the rasteriser)
    (both from the Windows XP SP3 zh-TW disc: data/external/winxp-sp3-tw/manifest.json)
    bold headings (Word's synthetic bold: neither has a bold face) -> the same font + a 0.02 em outline stroke
                                                 (FreeType embolden sweep: best at 2 % em for both)
    Times New Roman, Helvetica                -> themselves
MingLiU and DFKai-SB are DynaLab "tricky" fonts: composite glyphs placed by their TrueType instructions, which
Typst and most PDF viewers never run. bake() runs them through FreeType once and writes the placed outlines back,
subset to the glyphs used, into build/fonts/ (MingLiU.ttf, DFKai-SB.ttf).

Page 98 (a 2005 appendix) is real text in fonts the PDF embeds - PMingLiU, Arphic Ming, DFSongStd,
DFKaiShu-SB-Estd-BF (subsets, no character map): each is rebuilt with a character map from the PDF's own text
(baked the same way where tricky) and sets exactly the glyphs the PDF drew; each 18 pt example character takes the
UCS code printed under it (the PDF maps four to HKSCS-2001 private-use code points). These subsets hold only p. 98's
glyphs (76 of the 426 Ming and 6 of the 136 Kai characters the 2002 pages need) and are not the 2002 fonts.

Text is set in normal flow, one #t(...) per line: Type3 text (written by Distiller a character at a time) is joined
into lines on a baseline, split where a gap passes 1 em (a list number and its paragraph); real-font text (Helvetica
table cells, p. 98) keeps the PDF's own text objects. Each line gets the tracking that reproduces Word's justified
spacing (the mean of its regular gaps; Word's positions sit on a grid ±0.13 pt about it) and an explicit space only
where a character would drift more than TOL from its original position. Typst's own adjustments - the half-em trim
of CJK opening punctuation at a line start, compression of adjacent punctuation, no tracking where Han meets Latin or
at an explicit space - are not modelled from rules alone: the build compiles, reads back where Typst put every
character, folds the differences into each line's start and advances, and repeats (2 passes; all 93,961 characters
within 0.151 pt). The 港 that p. 14's title draws as a picture is set as text in the title's font.
Pictures (the 部件 and 例字 glyphs: 1-bit CCITT stencil masks; a few greyscale JPEGs) are the PDF's own images.

    python -m glyph_pdf.typeset [period|modern]   (default: both; needs typst on PATH)
        -> build/glyph-2002-accessible.pdf    the fonts it was printed in (MingLiU 3.21, DFKai-SB, ...)
           build/glyph-2002-modern-fonts.pdf  the same layout in the current DynaFont releases
        sources: build/{period,modern}/ (main.typ, lib.typ, pages/, build_report.json); shared assets
        img/, scan/, fonts/ (the Typst root is build/)

The output embeds Microsoft / DynaLab / Arphic fonts and the guide's own pictures: for analysis, not for
redistribution.
"""

from __future__ import annotations

import collections
import hashlib
import json
import re
import unicodedata
from functools import cache

from . import embed, inputs
from .paths import BUILD, DECISIONS as DECISIONS_DIR, source_date
from .extract import PDF, GLYPHS, _type3_maps, bitmap_hash

OUT = BUILD                       # the Typst root: img/, scan/, fonts/, <variant>/, the PDFs
SCANS = [7, 8, 9, 10, 11, 12, 53, 54, 55, 56, 57, 58]
# glyph.pdf has these pages as scans of printed pages; their born-digital sources survive (inputs.lock.json):
# the Kai guide = pp. 7-12, the Song guide = pp. 53-58, same text, line breaks and footnotes. They replace the scans.
GUIDES = {"Kai_Guide.pdf": range(7, 13), "Song_Guide.pdf": range(53, 59)}
SPLICE = {p: (name, i + 1) for name, r in GUIDES.items() for i, p in enumerate(r)}
GUIDE_CHARS = json.loads((DECISIONS_DIR / "guide_chars.json").read_text(encoding="utf-8"))   # source char -> as set


def guide_char(ch):
    """A guide character as stages 2 and 3 set it: decisions/guide_chars.json (with evidence) where a source's text
    layer gives a code point the fonts do not encode; stage 1 splices the source untouched."""
    return GUIDE_CHARS[ch]["char"] if ch in GUIDE_CHARS else ch

# family key -> Typst text arguments (lib.typ defines the same keys)
FAMILIES_PERIOD = {   # family key -> Typst text arguments (lib.typ defines the same keys)
    "ming": 'font: "MingLiU"',
    "mingb": 'font: "MingLiU", stroke: 0.02em + black',
    "kai": 'font: "DFKai-SB"',
    "kaib": 'font: "DFKai-SB", stroke: 0.02em + black',
    "tnr": 'font: "Times New Roman"',
    "tnrb": 'font: "Times New Roman", weight: "bold"',
    "helv": 'font: "Helvetica"',
    "helvo": 'font: "Helvetica", style: "oblique"',
    "arial": 'font: "Arial"',
}                     # + p. 98's embedded fonts, added by embedded_fonts()
FILES_PERIOD = {      # for metrics and the coverage check: family key -> (path, face index)
    "ming": (inputs.path("mingliu.ttc"), 0), "mingb": (inputs.path("mingliu.ttc"), 0),
    "kai": (inputs.path("kaiu.ttf"), None), "kaib": (inputs.path("kaiu.ttf"), None),
    "tnr": (inputs.path("Times New Roman.ttf"), None),
    "tnrb": (inputs.path("Times New Roman Bold.ttf"), None),
    "helv": (inputs.path("Helvetica.ttc"), 0), "helvo": (inputs.path("Helvetica.ttc"), 1),
    "arial": (inputs.path("Arial.ttf"), None),
}
# the same layout in the current DynaFont releases, for comparison (bold: the same synthetic stroke, tuned for them)
FAMILIES_MODERN = {
    "ming": 'font: "DFMingLight-B5"', "mingb": 'font: "DFMingLight-B5", stroke: 0.022em + black',
    "kai": 'font: "DFKaiShuW5-B5"', "kaib": 'font: "DFKaiShuW5-B5", stroke: 0.022em + black',
    "song": 'font: "DFHKStdSong-B5"',
    # the guides: 華康香港標準楷書 for DFPHKStdKai-Md (the 2002 release), 華康香港標準宋體 for 華康標準宋體 (bold: the
    # outline stroke; italic: slanted, as Word drew it), 華康細明體(P) for 新細明體
    "hkkai": 'font: "DFPHKStdKai-B5"', "hksong": 'font: "DFHKStdSong-B5"',
    "hksongb": 'font: "DFHKStdSong-B5", stroke: 0.022em + black', "hksongi": 'font: "DFHKStdSong-B5"',
    "pming": 'font: "DFPMingLight-B5"',
    **{k: v for k, v in FAMILIES_PERIOD.items() if k in ("tnr", "tnrb", "helv", "helvo", "arial")},
}
FILES_MODERN = {
    "ming": (inputs.path("DFFN_M3.ttc"), 0), "mingb": (inputs.path("DFFN_M3.ttc"), 0),
    "kai": (inputs.path("DFFN_K5.ttc"), 0), "kaib": (inputs.path("DFFN_K5.ttc"), 0),
    "song": (inputs.path("DFFK_S3.ttc"), 0),
    "hkkai": (inputs.path("DFFN_K4.ttc"), 1), "hksong": (inputs.path("DFFK_S3.ttc"), 0),
    "hksongb": (inputs.path("DFFK_S3.ttc"), 0), "hksongi": (inputs.path("DFFK_S3.ttc"), 0),
    "pming": (inputs.path("DFFN_M3.ttc"), 1),
    **{k: v for k, v in FILES_PERIOD.items() if k in ("tnr", "tnrb", "helv", "helvo", "arial")},
}
# the born-digital guides (glyph.pdf's scanned pages) in the modern variant: their fonts migrated. The Song guide's
# font names are Big5 bytes read as Latin-1: 'µØ±d¼Ð·Ç§ºÅé' = 華康標準宋體, '·s²Ó©úÅé' = 新細明體
GUIDE_REAL = {"DFPHKStdKai-Md-HK-BF": "hkkai", "DFPHKStdKai-Md-HK-BF+1": "hkkai", "DFPHKStdKai-Md-HK-BF+2": "hkkai",
              "MingLiU": "ming", "TimesNewRomanPSMT": "tnr", "TimesNewRoman": "tnr",
              'µØ±d¼Ð·Ç§ºÅé': "hksong", 'µØ±d¼Ð·Ç§ºÅé,Bold': "hksongb", 'µØ±d¼Ð·Ç§ºÅé,Italic': "hksongi", '·s²Ó©úÅé': "pming"}
MODERN_P98 = {"pming05": "ming", "ming05": "ming", "song05": "song", "kai05": "kai", "msung05": "song"}
VARIANTS = {   # name -> (output PDF, families, font files)
    "period": ("glyph-2002-accessible.pdf", FAMILIES_PERIOD, FILES_PERIOD),
    "modern": ("glyph-2002-modern-fonts.pdf", FAMILIES_MODERN, FILES_MODERN),
}
FAMILIES, FONT_FILES = {}, {}      # the variant being built (run() fills them)

REAL = {"Helvetica": "helv", "Helvetica-Oblique": "helvo", "TimesNewRomanPSMT": "tnr", "TimesNewRomanPS-BoldMT": "tnrb",
        "ArialMT": "arial",
        # p. 98's embedded CJK fonts, used as embedded (embedded_fonts() gives them a character map)
        "PMingLiU": "pming05", "Ming": "ming05", "DFSongStd": "song05", "DFKaiShu-SB-Estd-BF": "kai05",
        "MSungHKSCS-Light-UExtB": "msung05"}

LIB = """// Helpers for the page files: everything is placed absolutely, in PDF points from the page's top-left corner.
#let F = (
%s
)
// t: one line of text set in normal flow from its origin (x, y) on the baseline. body is a string, or an array of
// strings and numbers (a number = horizontal space in pt where the original spacing departs from the line's
// tracking). Typst's own CJK adjustments (half-em trim of opening punctuation at line start, compression of
// adjacent punctuation) stay on: the builder measures them and folds them into x and the spaces.
#let SLANT = (hksongi: -12deg)      // italic drawn by slanting (Word's synthetic italic)
#let t(f, size, x, y, body, tr: 0, fill: black) = {
  let txt = text(..F.at(f), size: size * 1pt, tracking: tr * 1pt, fill: fill, top-edge: "baseline", bottom-edge: "baseline",
    cjk-latin-spacing: none, kerning: false, ligatures: false,
    if type(body) == str { body } else { body.map(b => if type(b) == str { b } else { h(b * 1pt) }).join() })
  place(top + left, dx: x * 1pt, dy: y * 1pt, if f in SLANT { skew(ax: SLANT.at(f), origin: bottom + left, txt) } else { txt })
}
#let R(x, y, w, h, fill: none, stroke: none) = place(top + left, dx: x * 1pt, dy: y * 1pt,
  rect(width: w * 1pt, height: h * 1pt, fill: fill, stroke: stroke, inset: 0pt, outset: 0pt))
#let L(x1, y1, x2, y2, w, paint: black) = place(top + left,
  line(start: (x1 * 1pt, y1 * 1pt), end: (x2 * 1pt, y2 * 1pt), stroke: w * 1pt + paint))
#let I(path, x, y, w, h) = place(top + left, dx: x * 1pt, dy: y * 1pt,
  image(path, width: w * 1pt, height: h * 1pt, fit: "stretch"))   // the PDF's own scaling, not uniform
#let P(w, h, body) = page(width: w * 1pt, height: h * 1pt, margin: 0pt, body)
"""


def _n(v):
    return f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) >= 0.005 else "0"


def _rgb(c):
    if c is None:
        return "none"
    c = tuple(c) + (0,) * (3 - len(c)) if len(c) < 3 else tuple(c)
    if c == (0, 0, 0):
        return "black"
    if c == (1, 1, 1):
        return "white"
    return "rgb(" + ", ".join(f"{round(255 * v)}" for v in c[:3]) + ")"


def _str(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def classify_type3(doc, gmap):
    """Type3 font xref -> (family key, votes). Distiller makes one Type3 font per Windows font and size, so the whole
    font takes one family: the one most of its glyphs were matched in (glyphs read from the text layer, the notes' hex
    digits, carry no vote); an all-ASCII tie goes to Times New Roman. It is bold when most of its glyphs are flagged
    as the bold heading face (MingLiU, DFKai -> synthetic bold). The heading's Latin ("GB", brackets) is regular Times
    New Roman: compared directly, its glyphs do not favour Times New Roman Bold."""
    out = {}
    for page in doc:
        for f in page.get_fonts(full=True):
            if f[2] != "Type3" or f[0] in out:
                continue
            cp = int(re.search(r"/CharProcs\s+(\d+) 0 R", doc.xref_object(f[0])).group(1))
            votes, bold, n, ascii_only = collections.Counter(), 0, 0, True
            for x in {int(v) for v in re.findall(r"\s(\d+) 0 R", doc.xref_object(cp))}:
                g = gmap.get(bitmap_hash(doc, x))
                if not g or not g["char"].strip():
                    continue
                s = g["source"]
                ascii_only &= g["char"].isascii()
                fam = "ming" if s.startswith("MingLiU") else "kai" if s.startswith("DFKai") else \
                      "tnr" if s.startswith("Times") else None
                if fam:
                    votes[fam] += 1
                    n += 1
                    bold += "bold heading" in s
            top = votes.most_common()
            fam = top[0][0] if top else "ming"
            if len(top) > 1 and top[0][1] == top[1][1] and ascii_only:
                fam = "tnr"
            if 2 * bold > n:
                fam = {"ming": "mingb", "kai": "kaib"}.get(fam, fam)   # Latin stays regular: the flag there only marks a weak match
            out[f[0]] = (fam, dict(votes, bold=bold))
    return out


_TOK = re.compile(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>|/[^\s/\[\]()<>{}%]+|[-+]?(?:\d+\.?\d*|\.\d+)|[A-Za-z'\"*]+|[\[\]]")


def _image_fills(doc, page):
    """Image XObject name -> [fill colour (r, g, b) at each of its Do's, in order], from the page's content stream:
    a stencil mask paints in the current fill colour (the 例字 masks paint white over a black square)."""
    names = {img[7]: img[0] for img in page.get_images(full=True)}
    stack, fill, ops, out = [], (0.0, 0.0, 0.0), [], collections.defaultdict(list)
    for tok in _TOK.findall(page.read_contents()):
        c = tok[:1]
        if c in b"/(<[]" or c.isdigit() or c in b"-+.":
            ops.append(tok)
            continue
        op = tok.decode("latin1")
        nums = [float(t) for t in ops if t[:1].isdigit() or t[:1] in b"-+."]
        if op == "q":
            stack.append(fill)
        elif op == "Q" and stack:
            fill = stack.pop()
        elif op in ("sc", "scn", "g", "rg", "k") and nums:
            v = nums[-(1 if op == "g" else 3 if op == "rg" else 4 if op == "k" else len(nums)):]
            fill = (v[0],) * 3 if len(v) == 1 else tuple(v[:3]) if len(v) == 3 else \
                tuple((1 - v[i]) * (1 - v[3]) for i in range(3)) if len(v) == 4 else fill
        elif op == "Do" and ops and ops[-1][:1] == b"/":
            name = ops[-1][1:].decode("latin1")
            if name in names:
                out[names[name]].append(fill)
        ops = []
    return out


def _p98_codes(page):
    """Page 98's example code labels: [(x, y, code)] from the 6 pt Times text."""
    out = []
    for sp in page.get_texttrace():
        if not sp["font"].startswith("TimesNewRoman") or round(sp["size"]) != 6:
            continue
        word = []
        for c in list(sp["chars"]) + [(32, 0, (0, 0), None)]:
            if c[0] in (32, 42) or c[3] is None:          # codes are split by spaces, or only by the "*" mark
                s = "".join(chr(w[0]) for w in word)
                if re.fullmatch(r"[0-9A-F]{4,5}", s) and not re.fullmatch(r"[01]{4}", s):
                    out.append((word[0][2][0], word[0][2][1], s))
                word = []
            else:
                word.append(c)
    return out


IMAGE_TEXT = {419: "港"}   # pictures standing in for a character: p. 14's title sets 港 as an image (its own font
                           # lacked the glyph?); the rebuild sets the character in the title's font instead


def page_parts(doc, pno, gmap, t3fam, imgdir, report, align_ink=True, real=None, image_text=None):
    """A page's drawings and pictures as Typst lines, and its text as runs [[family, size, y, colour, [(char, x)]]]."""
    page = doc[pno - 1]
    W, H = page.rect.width, page.rect.height
    out = [f"// page {pno}", f"#P({_n(W)}, {_n(H)})["]
    # vector drawings: table rules (thin filled rectangles), cell frames, lines
    for d in sorted(page.get_drawings(), key=lambda d: d["seqno"]):
        fill, col, w = d.get("fill"), d.get("color"), d.get("width") or 0
        for it in d["items"]:
            if it[0] == "re":
                r = it[1]
                st = f", stroke: {_n(w)}pt + {_rgb(col)}" if "s" in d["type"] and col is not None else ""
                fl = f", fill: {_rgb(fill)}" if "f" in d["type"] and fill is not None else ""
                out.append(f"#R({_n(r.x0)}, {_n(r.y0)}, {_n(r.width)}, {_n(r.height)}{fl}{st})")
            elif it[0] == "l":
                a, b = it[1], it[2]
                out.append(f"#L({_n(a.x)}, {_n(a.y)}, {_n(b.x)}, {_n(b.y)}, {_n(w)}"
                           + (f", paint: {_rgb(col)}" if col not in (None, (0, 0, 0)) else "") + ")")
            else:
                report["drawing items skipped"][it[0]] += 1
    # pictures
    fills, seen, as_text = _image_fills(doc, page), collections.Counter(), []
    inline = [b for b in page.get_text("dict")["blocks"] if b["type"] == 1]    # inline images (BI ... EI): no xref
    for info in page.get_image_info(xrefs=True):
        x = info["xref"]
        if not x:
            b = info["bbox"]
            blk = next((k for k in inline if all(abs(p - q) < 0.5 for p, q in zip(k["bbox"], b))), None)
            if blk is None:
                report["inline images not found"] += 1
                continue
            name = _save_bytes(blk["image"], blk.get("ext", "png"), flip_y=info["transform"][3] < 0)
            out.append(f'#I("/{name}", {_n(b[0])}, {_n(b[1])}, {_n(b[2] - b[0])}, {_n(b[3] - b[1])})')
            continue
        if x in (IMAGE_TEXT if image_text is None else image_text):
            as_text.append((IMAGE_TEXT[x], info["bbox"]))
            continue
        k = seen[x]; seen[x] += 1
        fill = fills[x][k] if k < len(fills[x]) else (0.0, 0.0, 0.0)
        tr = info["transform"]                   # page space: a normally oriented image has a > 0 and d > 0
        name = _save_image(doc, x, imgdir, fill, flip_x=tr[0] < 0, flip_y=tr[3] < 0)
        b = info["bbox"]
        out.append(f'#I("/{name}", {_n(b[0])}, {_n(b[1])}, {_n(b[2] - b[0])}, {_n(b[3] - b[1])})')
    # text
    t3 = _type3_maps(doc, page)
    codes = _p98_codes(page) if pno == 98 and real is None else []
    fms = {fx: float(re.search(r"/FontMatrix\s*\[\s*([-\d.]+)", doc.xref_object(fx)).group(1)) for fx, _ in t3.values()}
    runs = []                                  # [[family, size, y, colour, [(char, x)]]]
    for span_no, sp in enumerate(page.get_texttrace()):
        chars = sp["chars"]
        if sp["font"] in t3:
            fx, cmap = t3[sp["font"]]
            fam = t3fam[fx][0]
            seq = []
            for c in chars:
                g = cmap.get(c[1])
                ch = gmap.get(bitmap_hash(doc, g[1]), {}).get("char") if g else None
                if ch is None:
                    if g and b"ID\n" in doc.xref_stream(g[1]):
                        report["undecoded glyphs"] += 1
                    elif g:
                        seq.append((" ", c[2]))       # an empty glyph: a space
                    continue
                if ord(ch) not in _cmap(fam):
                    ch = unicodedata.normalize("NFKC", ch)
                o = c[2]
                # where the modern glyph's ink would sit off the original's by more than 4 % em (a different
                # side-bearing: substituted Latin, some punctuation), move the origin to put the ink back
                ref, new = (_t3_ink_center(doc, g[1], fms[fx]), _ink_center(fam, ch)) if align_ink else (None, None)
                if align_ink and ref is not None and new is not None and abs(ref - new) > 0.04:
                    o = (o[0] + (ref - new) * sp["size"], o[1])
                    report["ink-aligned"][f"{fam} {ch}"] += 1
                seq.append((ch, o))
        else:
            base = re.sub(r"^[A-Z]{6}\+", "", sp["font"])          # a subset's tag, not a "+1" suffix
            fam = (REAL if real is None else real).get(base)
            if fam is None:
                report["unmapped fonts"][base] += 1
                continue
            seq = []
            for c in chars:
                ch = chr(c[0]) if real is None else guide_char(chr(c[0]))
                if fam.endswith("05") and ch.strip() and round(sp["size"]) == 18 and ch != "…":
                    # an example character: from the UCS code printed under it (the PDF maps four to HKSCS-2001
                    # private-use code points); the glyph stays the one the PDF drew
                    x0, y0 = c[2]
                    near = [k for k in codes if 0 < k[1] - y0 < 25 and abs(k[0] - x0) < 6]
                    if near:
                        new = chr(int(min(near, key=lambda k: abs(k[0] - x0))[2], 16))
                        if ch != new:
                            report["p98 re-coded"].append(f"{ch!r}->{new} U+{ord(new):04X}")
                        ch = new
                    else:
                        report["p98 example without code"].append(ch)
                if fam.endswith("05") and ch.strip():
                    report["embedded glyphs"][(fam, sp["font"])].add((ch, c[1]))
                seq.append((ch, c[2]))
        # runs: consecutive characters on one baseline; whitespace kept as single spaces inside a run
        for ch, o in seq:
            key = [fam, round(sp["size"], 2), round(o[1], 2), tuple(sp["color"][:3])]
            # Distiller wrote Type3 text a character at a time: those spans are joined into lines. Real-font text
            # (Helvetica in the tables, p. 98) keeps the PDF's own text objects, one per table cell.
            own = sp["font"] not in t3 and runs and runs[-1][5:] != [span_no]
            if ch.strip():
                report["chars"][fam].add(ch)
            last = runs[-1] if runs else None
            if last and not own and last[:4] == key and o[0] > last[4][-1][1] and (sp["font"] not in t3 or
                    o[0] - last[4][-1][1] - _advance(fam, last[4][-1][0]) * sp["size"] < sp["size"]):
                # same line: no more than 1 em beyond the previous character (table cells, a list number and
                # its paragraph, are separate runs)
                if ch.strip() or last[4][-1][0] != " ":
                    last[4].append((ch if ch.strip() else " ", o[0]))
            elif ch.strip():
                runs.append(key + [[(ch, o[0])], span_no])
    for r in runs:
        del r[5:]
        while r[4][-1][0] == " ":
            r[4].pop()
        # no space beside CJK punctuation: Typst maps the bracket twice in the text it writes for " 《"; the gap is
        # kept by the characters' positions anyway
        cs = r[4]
        r[4] = [c for i, c in enumerate(cs) if not (c[0] == " " and ((i and cs[i - 1][0] in PUNCT) or
                                                                     (i + 1 < len(cs) and cs[i + 1][0] in PUNCT)))]
    for ch, b in as_text:                         # a character drawn as a picture: into the run on its line
        line = [r for r in runs if b[1] - 2 < r[2] < b[3] + 2]
        r = max((r for r in line if r[4][-1][1] < b[0]), key=lambda r: r[4][-1][1])      # the text before it
        nxt = min((q for q in line if q[4][0][1] > b[0] and q[:4] == r[:4]), key=lambda q: q[4][0][1], default=None)
        x = (r[4][-1][1] + nxt[4][0][1]) / 2 if nxt else b[0]                            # its slot
        r[4].append((ch, x))
        if nxt:                                                                           # one line again
            r[4].extend(nxt[4])
            runs.remove(nxt)
        report["pictures set as text"].append(f"p{pno} {ch}")
        report["chars"][r[0]].add(ch)
    out.append("]")
    return out, runs


def _save_bytes(data, ext, flip_y=False):
    """An inline image's bytes as a file named by content (turned upright when drawn upside down)."""
    import pymupdf
    if flip_y:
        pm = pymupdf.Pixmap(data)
        rows = [pm.samples[i * pm.stride:(i + 1) * pm.stride] for i in range(pm.height)]
        data, ext = pymupdf.Pixmap(pm.colorspace, pm.width, pm.height, b"".join(reversed(rows)), pm.alpha).tobytes("png"), "png"
    name = f"img/{hashlib.sha1(data).hexdigest()[:16]}.{'jpg' if ext in ('jpeg', 'jpg') else ext}"
    if not (OUT / name).exists():
        (OUT / name).write_bytes(data)
    return name


def _save_image(doc, xref, imgdir, fill=(0.0, 0.0, 0.0), flip_x=False, flip_y=False):
    """A picture as a file, named by content. A stencil mask -> PNG in its fill colour on a transparent ground; other
    images as stored (JPEG kept byte for byte) unless flipped in placement, when the pixels are flipped instead."""
    import pymupdf
    key = (xref, fill, flip_x, flip_y)
    if key in imgdir:
        return imgdir[key]
    ex = doc.extract_image(xref)
    mask = "/ImageMask true" in doc.xref_object(xref)
    if mask or flip_x or flip_y or ex["ext"] not in ("png", "jpeg", "jpg"):
        pm = pymupdf.Pixmap(doc, xref)
        if mask:                                 # PyMuPDF gives the mask as alpha: 255 = paint
            rgb = bytes(round(255 * v) for v in fill)
            px = bytearray(4 * len(pm.samples))
            for i in range(3):
                px[i::4] = rgb[i:i + 1] * len(pm.samples)
            px[3::4] = pm.samples
            pm = pymupdf.Pixmap(pymupdf.csRGB, pm.width, pm.height, bytes(px), True)
        elif pm.colorspace and pm.colorspace.n not in (1, 3):
            pm = pymupdf.Pixmap(pymupdf.csRGB, pm)
        if flip_x or flip_y:

            if flip_y:
                rows = [pm.samples[i * pm.stride:(i + 1) * pm.stride] for i in range(pm.height)]
                pm = pymupdf.Pixmap(pm.colorspace, pm.width, pm.height, b"".join(reversed(rows)), pm.alpha)
            if flip_x:
                raise NotImplementedError("horizontally flipped image")
        data, ext = pm.tobytes("png"), "png"
    else:
        data, ext = ex["image"], ex["ext"]
    name = f"img/{hashlib.sha1(data).hexdigest()[:16]}.{'jpg' if ext == 'jpeg' else ext}"
    path = OUT / name
    if not path.exists():
        path.write_bytes(data)
    imgdir[key] = name
    return name


def guide_file(name):
    """A guide PDF where Typst can read it (build/guides/), copied from the verified input."""
    import shutil
    dst = OUT / "guides" / name
    dst.parent.mkdir(parents=True, exist_ok=True)
    src = inputs.path(name)
    if not dst.exists() or dst.read_bytes() != src.read_bytes():
        shutil.copyfile(src, dst)
    return f"/guides/{name}"


def guide_parts(doc, pno, gmap, imgdir, report):
    """A scanned page, modern variant: its born-digital source page read like any other page (drawings, pictures,
    text with each character's origin; GUIDE_REAL maps its fonts to their current releases), scaled onto the original
    page's box. -> (head lines, runs)."""
    name, n = SPLICE[pno]
    g = _guide_doc(name)
    out, runs = page_parts(g, n, gmap, {}, imgdir.setdefault(name, {}), report, align_ink=False, real=GUIDE_REAL,
                           image_text={})
    W, H = doc[pno - 1].rect.width, doc[pno - 1].rect.height
    sx, sy = W / g[n - 1].rect.width, H / g[n - 1].rect.height
    def scale(line):                    # #R / #L / #I: numbers alternate x, y (#L: x1, y1, x2, y2, width)
        m = re.match(r'(#[RLI]\()(.*)\)$', line)
        if not m:
            return line
        args = [a.strip() for a in re.split(r",(?![^()]*\))", m.group(2))]
        k = 0
        for i, a in enumerate(args):
            if re.fullmatch(r"-?[\d.]+", a) and k < (4 if m.group(1) != "#L(" else 4):
                args[i] = _n(float(a) * (sx if k % 2 == 0 else sy)); k += 1
        return m.group(1) + ", ".join(args) + ")"
    out = [f"// page {pno}: {name} p. {n} (its born-digital source) re-set, fonts migrated", f"#P({_n(W)}, {_n(H)})["] + \
          [scale(l) for l in out[2:]]
    runs = [[fam, size, round(y * sy, 2), col, [(ch, x * sx) for ch, x in cs]] for fam, size, y, col, cs in runs]
    return out, runs


@cache
def _guide_doc(name):
    import pymupdf
    return pymupdf.open(inputs.path(name))


def splice_typ(doc, pno):
    """A scanned page replaced by its born-digital source page (vector: its own text and embedded fonts), scaled to
    the original page's box (the guides' pages are 595 x 842 and 596 x 842 pt; the scans 595.15 x 842.09)."""
    name, n = SPLICE[pno]
    W, H = doc[pno - 1].rect.width, doc[pno - 1].rect.height
    path, note = guide_file(name), ""
    if name == embed.SRC:                          # its fonts are named, not embedded: embed them (see embed.py)
        path, note = "/" + str(embed.build().relative_to(OUT)), ", its fonts embedded"
    return (f"// page {pno}: the scan replaced by {name} p. {n}, its born-digital source{note}\n#P({_n(W)}, {_n(H)})[\n"
            f'#place(top + left, image("{path}", page: {n}, width: {_n(W)}pt, height: {_n(H)}pt, fit: "stretch"))\n]\n')


def bake(src, index, gids, family, out, cmap=None, embolden=0.0, slant=0, hint=True):
    """A usable copy of a DynaLab "tricky" font (MingLiU, PMingLiU, DFKai-SB: glyphs are composites whose
    components only fall into place when the font's TrueType instructions run - FreeType runs them, Typst and most
    PDF viewers do not): subset to the glyphs needed (ids kept), each outline replaced by the one FreeType produces
    with the font's own instructions at 1024 ppem (= the em: one unit per pixel), instructions then dropped.
    src: font file; gids: glyph ids to bake; cmap: {code point: glyph id} for fonts that have none (embedded).
    Synthetic styles (Windows' for a font without that face): embolden (em, FreeType's outline emboldening: each
    stroke that much wider) and slant (degrees, a shear about the baseline); hint=False takes the outlines as drawn."""
    import ctypes
    import math
    import freetype
    from fontTools import subset
    from fontTools.pens.areaPen import AreaPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont, newTable
    from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
    t = TTFont(src, fontNumber=index, recalcTimestamp=False) if index is not None else TTFont(src, recalcTimestamp=False)
    order = t.getGlyphOrder()
    upm = t["head"].unitsPerEm
    if "cmap" not in t:                            # an embedded subset: an empty one until ours is written below
        st = CmapSubtable.newSubtable(4)
        st.platformID, st.platEncID, st.language, st.cmap = 3, 1, 0, {}
        t["cmap"] = newTable("cmap")
        t["cmap"].tableVersion, t["cmap"].tables = 0, [st]
    opts = subset.Options()
    opts.hinting, opts.retain_gids, opts.notdef_outline, opts.name_IDs, opts.layout_features = False, True, True, ["*"], []
    sub = subset.Subsetter(opts)
    sub.populate(glyphs=[order[g] for g in gids])
    sub.subset(t)
    ft = freetype.Face(str(src), index or 0)
    ft.set_char_size(upm * 64, 0, 72, 72)          # ppem = upm
    tricky = bool(ft.face_flags & (1 << 13))
    shear = math.tan(math.radians(slant))
    for g in gids:
        ft.load_glyph(g, freetype.FT_LOAD_NO_BITMAP | (0 if hint else freetype.FT_LOAD_NO_HINTING))
        if embolden:
            freetype.FT_Outline_Embolden(ctypes.byref(ft.glyph._FT_GlyphSlot.contents.outline), round(embolden * upm * 64))
        rec = []                                   # contours as recorded pen calls
        q = lambda v: (round((v.x + v.y * shear) / 64), round(v.y / 64))
        def move(a, _):
            rec.append([("moveTo", (q(a),))])
        line = lambda a, _: rec[-1].append(("lineTo", (q(a),)))
        conic = lambda c, a, _: rec[-1].append(("qCurveTo", (q(c), q(a))))
        cubic = lambda c1, c2, a, _: rec[-1].append(("curveTo", (q(c1), q(c2), q(a))))
        ft.glyph.outline.decompose(None, move, line, conic, cubic)
        pen = TTGlyphPen(None)
        for contour in rec:          # zero-area contours are the instructions' reference points, not ink
            area = AreaPen()
            for op, args in contour + [("closePath", ())]:
                getattr(area, op)(*args)
            if abs(area.value) < 1:
                continue
            for op, args in contour + [("closePath", ())]:
                getattr(pen, op)(*args)
        name = order[g]
        glyph = pen.glyph()
        glyph.recalcBounds(t["glyf"])
        t["glyf"][name] = glyph
        t["hmtx"][name] = (t["hmtx"][name][0], glyph.xMin if glyph.numberOfContours else 0)
    if cmap is not None:
        tables = []
        for pid, eid, fmt, m in ((3, 1, 4, {k: order[v] for k, v in cmap.items() if k < 0x10000}),
                                 (3, 10, 12, {k: order[v] for k, v in cmap.items()})):
            st = CmapSubtable.newSubtable(fmt)
            st.platformID, st.platEncID, st.language, st.cmap = pid, eid, 0, m
            if fmt == 12:
                st.reserved, st.length, st.nGroups = 0, 0, 0
            tables.append(st)
        t["cmap"] = newTable("cmap")
        t["cmap"].tableVersion, t["cmap"].tables = 0, tables
    if "post" not in t:
        t["post"] = newTable("post")
        t["post"].formatType, t["post"].italicAngle, t["post"].underlinePosition = 3.0, 0, -100
        t["post"].underlineThickness, t["post"].isFixedPitch = 50, 0
        t["post"].minMemType42 = t["post"].maxMemType42 = t["post"].minMemType1 = t["post"].maxMemType1 = 0
    t["name"].names = []
    for nid, v in ((1, family), (2, "Regular"), (4, family), (6, family.replace(" ", "-")), (16, family)):
        t["name"].setName(v, nid, 3, 1, 0x409)
    t.save(out)
    return tricky


def original_fonts(report):
    """MingLiU 3.21 and DFKai-SB 5.00, baked (see bake) for the characters the pages set in them."""
    (OUT / "fonts").mkdir(exist_ok=True)
    for fams, family in ((("ming", "mingb"), "MingLiU"), (("kai", "kaib"), "DFKai-SB")):
        src, index = FONT_FILES[fams[0]]
        cmap = _font(fams[0]).getBestCmap()
        order = _font(fams[0]).getGlyphOrder()
        chars = set().union(*(report["chars"][f] for f in fams))
        gids = sorted({order.index(cmap[ord(c)]) for c in chars if ord(c) in cmap})
        out = OUT / "fonts" / f"{family}.ttf"
        tricky = bake(src, index, gids, family, out)
        report["fonts"][family] = f"{src.name} face {index or 0}: {len(gids)} glyphs baked (tricky: {tricky})"


def embedded_fonts(doc, glyphs, report):
    """p. 98's embedded CJK subsets (CIDFontType2, glyphs at their original ids, no character map) as usable fonts:
    a cmap from the characters set on the page to the glyph the PDF drew for each, unique family names, a post
    table. -> build/fonts/<family key>.ttf, registered in FAMILIES / FONT_FILES."""
    import tempfile
    (OUT / "fonts").mkdir(exist_ok=True)
    xrefs = {f[3].split("+")[-1]: f[0] for f in doc[97].get_fonts(full=True)}
    for (fam, base), pairs in sorted(glyphs.items()):
        cmap = {}
        for ch, gid in sorted(pairs):
            if cmap.get(ord(ch), gid) != gid:
                report["embedded glyph conflicts"].append(f"{fam} {ch}")
            cmap[ord(ch)] = gid
        family = f"Guide2005 {base.split('+')[-1]}"
        path = OUT / "fonts" / f"{fam}.ttf"
        with tempfile.NamedTemporaryFile(suffix=".ttf") as tmp:
            tmp.write(doc.extract_font(xrefs[base.split("+")[-1]])[3]); tmp.flush()
            tricky = bake(tmp.name, None, sorted(set(cmap.values())), family, path, cmap)
        # the subset has no space glyph: Times New Roman (a locked input) sets p. 98's spaces
        FAMILIES[fam] = f'font: ("{family}", "Times New Roman")'
        FONT_FILES[fam] = (path, None)
        report["fonts"][family] = f"embedded in p. 98: {len(cmap)} characters (tricky: {tricky})"


def _t3_ink_center(doc, xref, fm):
    """Horizontal centre of a Type3 glyph's ink, in text-space ems from its origin (None for an empty glyph). The
    CharProc draws a W x H 1-bit bitmap (0 = ink) over the box a x d at (e, f) in glyph units; FontMatrix fm."""
    st = doc.xref_stream(xref)
    m = re.search(rb"([-\d.]+)\s+[-\d.]+\s+[-\d.]+\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+cm", st)
    wh = re.search(rb"/W (\d+)\s*/H (\d+)", st)
    if not m or not wh or b"ID\n" not in st:
        return None
    a, e = float(m.group(1)), float(m.group(3))
    w, h = map(int, wh.groups())
    data, rowb = st[st.index(b"ID\n") + 3:], (w + 7) // 8
    cols = [x for x in range(w) if any(not (data[r * rowb + x // 8] >> (7 - x % 8)) & 1 for r in range(h))]
    if not cols:
        return None
    return (e + (cols[0] + cols[-1] + 1) / 2 / w * a) * fm


@cache
def _ink_center(fam, ch):
    """Horizontal centre of a font's glyph ink, in ems from its origin: from FreeType's rendering at INK_PPEM, which
    runs the instructions of tricky fonts (raw composite outlines are misplaced, and their bounding boxes include
    zero-area reference contours)."""
    import freetype
    path, idx = FONT_FILES[fam]
    face = _ft(str(path), idx or 0)
    gi = face.get_char_index(ord(ch))
    if not gi:
        return None
    face.load_glyph(gi, freetype.FT_LOAD_RENDER)
    import numpy as np
    bm = face.glyph.bitmap
    if not bm.rows:
        return None
    cols = np.nonzero((np.array(bm.buffer, np.uint8).reshape(bm.rows, bm.pitch)[:, :bm.width] > 127).any(0))[0]
    if not len(cols):
        return None
    return (face.glyph.bitmap_left + (cols[0] + cols[-1] + 1) / 2) / INK_PPEM


INK_PPEM = 256


@cache
def _ft(path, index):
    import freetype
    face = freetype.Face(path, index)
    face.set_pixel_sizes(0, INK_PPEM)
    return face


@cache
def _font(fam):
    from fontTools.ttLib import TTFont
    path, idx = FONT_FILES[fam]
    return TTFont(path, fontNumber=idx) if idx is not None else TTFont(path)


@cache
def _cmap(fam):
    return _font(fam).getBestCmap()


PASSES = 6
OPEN = "「『（《〈【〔〖〘〚〝‘“"
PUNCT = OPEN + "」』）》〉】〕〗〙〛〞’”，。、：；！？︰"
TOL = 0.15        # pt: a character may sit this far from its original position before a line gets an explicit space


@cache
def _advance(fam, ch):
    f = _font(fam)
    g = f.getBestCmap().get(ord(ch))
    return f["hmtx"][g][0] / f["head"].unitsPerEm if g else 0.5


def _script(ch):
    """Han / Latin / None (common: punctuation, digits, spaces) - enough to follow Typst's script runs here."""
    o = ord(ch)
    if 0x2E80 <= o <= 0x2FDF or o in (0x3005, 0x3006, 0x3007) or 0x3021 <= o <= 0x3029 or 0x3400 <= o <= 0x9FFF \
            or 0xF900 <= o <= 0xFAFF or 0x20000 <= o <= 0x3FFFF:
        return "Han"
    if ch.isalpha() and "LATIN" in unicodedata.name(ch, ""):
        return "Latin"
    return None


def layout(run, eff, start, tr=None):
    """A run's Typst parameters: (x, tracking, body items, space after each character). eff: advance of each
    character as Typst sets it (pt, tracking excluded); start: x correction for Typst's line-start adjustment.
    Tracking = the mean extra space; where the accumulated drift passes TOL, an explicit space puts the next
    character back. Typst tracks only inside a script run: not at an explicit space (so the space includes it) and
    not where Han meets Latin (punctuation and digits belong to the run they are in; leading ones to the next)."""
    cs = run[4]
    xs = [x for _, x in cs]
    if tr is None:
        gaps = sorted(xs[i + 1] - xs[i] - eff[i] for i in range(len(cs) - 1))
        med = gaps[len(gaps) // 2] if gaps else 0.0
        regular = [g for g in gaps if abs(g - med) < 0.5]   # Word's justified spacing: a grid, ±0.13 pt about the
        tr = round(sum(regular) / len(regular), 3) if regular else 0.0   # mean, so the mean keeps drift in bounds
        if abs(tr) < 0.02:
            tr = 0.0
    items, cur, pos, after = [], cs[0][0], xs[0], []
    script = _script(cs[0][0])                     # of the current script run (None until a strong character)
    for i in range(len(cs) - 1):
        nxt = _script(cs[i + 1][0])
        tracked = script is None or nxt is None or nxt == script
        step = tr if tracked else 0.0
        if abs(xs[i + 1] - (pos + eff[i] + step)) > TOL:
            gap = round(xs[i + 1] - pos - eff[i], 2)
            if abs(gap) < 0.01:        # Typst drops h(0pt) and tracks there after all
                gap = 0.01
            items += [cur, gap]        # Typst adjusts no punctuation at an explicit space (only at a line's start)
            cur, pos, script = "", pos + eff[i] + gap, None
            after.append(gap)
        else:
            pos += eff[i] + step
            if not tracked:
                script = None
            after.append(step)
        script = script or nxt
        cur += cs[i + 1][0]
    items.append(cur)
    return round(xs[0] + start, 2), tr, items, after


def _tstr(v):
    return _str(v)


def emit(run, lay):
    fam, size, y, color, _ = run
    x, tr, items, _ = lay
    body = _tstr(items[0]) if len(items) == 1 else \
        "(" + ", ".join(_tstr(i) if isinstance(i, str) else _n(i) for i in items if i != "") + ")"
    return (f'#t("{fam}", {_n(size)}, {_n(x)}, {_n(y)}, {body}' + (f", tr: {tr:g}" if tr else "")
            + ("" if color == (0, 0, 0) else f", fill: {_rgb(color)}") + ")")


def measure(pdf_path, pages_runs, lays):
    """Where Typst put each run's characters: per run, the x of each character (None where unmatched), and the
    largest baseline error."""
    import difflib
    import pymupdf
    out = pymupdf.open(pdf_path)
    res = {}
    for pno, runs in pages_runs.items():
        got = [(chr(c[0]), c[2]) for sp in out[pno - 1].get_texttrace() if sp["type"] != 1   # 1: the stroke pass
               for c in sp["chars"] if c[0] != 0x2060]                                  # of bold text
        want = [(ri, ci, ch) for ri, r in enumerate(runs) for ci, (ch, _) in enumerate(r[4])]
        sm = difflib.SequenceMatcher(None, [w[2] for w in want], [g[0] for g in got], autojunk=False)
        pos = {}
        for a, b, n in sm.get_matching_blocks():
            for k in range(n):
                pos[want[a + k][:2]] = got[b + k][1]
        res[pno] = [[pos.get((ri, ci)) for ci in range(len(r[4]))] for ri, r in enumerate(runs)]
    return res


def check_coverage(report):
    missing = {}
    for fam, chars in report["chars"].items():
        if fam not in FONT_FILES:
            continue
        m = sorted(c for c in chars if ord(c) not in _cmap(fam))
        if m:
            missing[fam] = "".join(m)
    return missing


TYPST_FONTS = {      # the fonts each Typst compile may use, all from inputs/ (and stage 1's baked fonts, build/fonts)
    "period": ["Times New Roman.ttf", "Times New Roman Bold.ttf", "Helvetica.ttc", "Arial.ttf"],
    "modern": ["DFFN_M3.ttc", "DFFN_K5.ttc", "DFFK_S3.ttc", "DFFN_K4.ttc", "Times New Roman.ttf", "Times New Roman Bold.ttf",
               "Helvetica.ttc", "Arial.ttf"],
    "2026": ["DFFK_S3.ttc", "DFPHKNewStdKai-B5.ttf", "DFFN_K4.ttc", "Times New Roman.ttf", "Times New Roman Bold.ttf",
             "Times New Roman Italic.ttf", "Helvetica.ttc"],
}


def font_dir(target) -> list[str]:
    """Typst's font arguments for one compile: a directory (build/typst-fonts/<target>) holding links to the fonts it
    is made with - its inputs, and for stage 1 the baked fonts. Stages 1 and 2 use exactly those, with system and
    Typst's embedded fonts off, so no font comes from anywhere else (and the unbaked MingLiU in inputs/ never stands in
    for the baked one). glyph-2026 may use any font: the inputs present first, then whatever is installed (its font
    stacks name fallbacks)."""
    import shutil
    d = OUT / "typst-fonts" / target
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    for name in TYPST_FONTS[target]:
        if target == "2026" and not inputs.path(name).exists():
            continue                                    # optional for glyph-2026: an installed font stands in
        (d / name).symlink_to(inputs.path(name).absolute())
    if target == "period":
        for f in sorted((OUT / "fonts").glob("*.ttf")):
            (d / f.name).symlink_to(f.absolute())
    if target == "2026":
        return ["--font-path", str(d)]
    return ["--ignore-system-fonts", "--ignore-embedded-fonts", "--font-path", str(d)]


def run(variant="period"):
    """variant "period": the fonts the guide was printed in (MingLiU 3.21, DFKai-SB, p. 98's embedded fonts) ->
    glyph-2002-accessible.pdf; "modern": the current DynaFont releases -> glyph-2002-modern-fonts.pdf. Both in
    build/ (the Typst root, with the shared img/, scan/, fonts/), sources in <variant>/."""
    import pymupdf
    inputs.verify(inputs.needed("1" if variant == "period" else "2"))
    pdf_name, fams_, files_ = VARIANTS[variant]
    FAMILIES.clear(); FAMILIES.update(fams_)
    FONT_FILES.clear(); FONT_FILES.update(files_)
    for f in (_font, _cmap, _advance, _ink_center):
        f.cache_clear()
    V = OUT / variant
    doc = pymupdf.open(PDF)
    gmap = json.loads(GLYPHS.read_text(encoding="utf-8"))
    for d in (V / "pages", OUT / "img", OUT / "scan"):
        d.mkdir(parents=True, exist_ok=True)
    t3fam = classify_type3(doc, gmap)
    report = {"chars": collections.defaultdict(set), "undecoded glyphs": 0, "unmapped fonts": collections.Counter(),
              "drawing items skipped": collections.Counter(), "ink-aligned": collections.Counter(), "pictures set as text": [], "embedded glyphs": collections.defaultdict(set),
              "embedded glyph conflicts": [], "fonts": {}, "inline images not found": 0, "p98 re-coded": [], "p98 example without code": []}
    imgdir = {}
    files, heads, pages_runs = [], {}, {}
    for pno in range(1, len(doc) + 1):
        if pno in SCANS and variant == "period":       # stage 1: the source page itself, spliced in
            heads[pno] = splice_typ(doc, pno)
        elif pno in SCANS:                             # stage 2: the source page re-set, its fonts migrated
            heads[pno], pages_runs[pno] = guide_parts(doc, pno, gmap, imgdir.setdefault("guides", {}), report)
        else:
            heads[pno], pages_runs[pno] = page_parts(doc, pno, gmap, t3fam, imgdir, report)
        files.append(f"pages/p{pno:03d}.typ")
    if variant == "period":
        original_fonts(report)
        embedded_fonts(doc, report["embedded glyphs"], report)
    else:                    # p. 98 in the modern fonts: body -> DFMingLight, the 18 pt examples -> DFHKStdSong
        for r in pages_runs[98]:
            if r[0] in MODERN_P98:
                r[0] = "song" if round(r[1]) == 18 and r[0] in ("ming05", "song05") else MODERN_P98[r[0]]
                report["chars"][r[0]].update(ch for ch, _ in r[4] if ch.strip())
    (V / "lib.typ").write_text(LIB % "\n".join(f"  {k}: ({v})," for k, v in FAMILIES.items()), encoding="utf-8")
    meta = doc.metadata
    (V / "main.typ").write_text(
        f"// {PDF.name} ({meta['producer']}, {meta['creationDate']}) rebuilt by glyph_pdf.typeset\n"
        f'#set document(title: {_str(meta["title"])})\n#set text(lang: "zh", region: "hk")\n'
        + "".join(f'#include "{f}"\n' for f in files), encoding="utf-8")
    # text: lay each run out in normal flow from the fonts' advances, compile, measure where Typst put every
    # character, fold the differences (its CJK punctuation adjustments) into the run's start and advances; repeat
    import subprocess
    eff = {k: [[_advance(r[0], ch) * r[1] for ch, _ in r[4]] for r in runs] for k, runs in pages_runs.items()}
    start = {k: [0.0] * len(runs) for k, runs in pages_runs.items()}
    trs = None              # each run's tracking, fixed by the first pass
    for it in range(PASSES):
        lays = {k: [layout(r, eff[k][i], start[k][i], trs[k][i] if it else None) for i, r in enumerate(runs)]
                for k, runs in pages_runs.items()}
        if not it:          # tracking is fixed after the first pass; later passes correct start and advances only
            trs = {k: [l[1] for l in ls] for k, ls in lays.items()}
        for pno in range(1, len(doc) + 1):
            src = heads[pno] if pno not in pages_runs else "\n".join(heads[pno][:-1] + [emit(r, l) for r, l in zip(pages_runs[pno], lays[pno])] + ["]"]) + "\n"
            (V / f"pages/p{pno:03d}.typ").write_text('#import "../lib.typ": *\n' + src, encoding="utf-8")
        subprocess.run(["typst", "compile", "--root", str(OUT), "--creation-timestamp", source_date(), *font_dir(variant)]
                       + ["main.typ", str(OUT / pdf_name)], cwd=V, check=True)
        got = measure(OUT / pdf_name, pages_runs, lays)
        errs, unmatched, worst = [], 0, []
        for k, runs in pages_runs.items():
            for i, r in enumerate(runs):
                g = got[k][i]
                unmatched += sum(v is None for v in g)
                e = [abs(v[0] - x) for v, (_, x) in zip(g, r[4]) if v is not None]
                errs += e
                if e:
                    worst.append((round(max(e), 2), k, "".join(ch for ch, _ in r[4])[:40], r[0], r[1]))
                if g[0] is not None:
                    start[k][i] -= g[0][0] - r[4][0][1]
                after = lays[k][i][3]
                for j in range(len(r[4]) - 1):
                    if g[j] is not None and g[j + 1] is not None:
                        eff[k][i][j] = g[j + 1][0] - g[j][0] - after[j]
        errs.sort()
        stat = {"pass": it + 1, "chars": len(errs), "unmatched": unmatched, "max": round(errs[-1], 3),
                "p99": round(errs[int(0.99 * len(errs))], 3), "over 0.2pt": int(sum(e > 0.2 for e in errs))}
        print(stat, flush=True)
        if it and errs[-1] <= TOL + 0.01:
            break
    report["layout"] = stat
    report["worst runs"] = sorted(worst, reverse=True)[:12]
    report["runs"] = sum(len(r) for r in pages_runs.values())
    report["explicit spaces"] = sum(sum(not isinstance(i, str) for i in l[2]) for ls in lays.values() for l in ls)
    report["single-string runs"] = sum(len(l[2]) == 1 for ls in lays.values() for l in ls)
    fams = collections.Counter(v[0] for v in t3fam.values())
    mixed = {x: v for x, v in t3fam.items() if len(v[1]) > 2}
    summary = {"type3 fonts by family": dict(fams), "type3 fonts with mixed votes": {str(k): v for k, v in mixed.items()},
               "images": sum(1 for v in imgdir.values() if not isinstance(v, dict)) + sum(len(d) for g in imgdir.values() if isinstance(g, dict) for d in g.values()),
               "image files": len({v for v in imgdir.values() if not isinstance(v, dict)} | {f for g in imgdir.values() if isinstance(g, dict) for d in g.values() for f in d.values()}),
               "undecoded glyphs": report["undecoded glyphs"], "unmapped fonts": dict(report["unmapped fonts"]),
               "drawing items skipped": dict(report["drawing items skipped"]),
               "ink-aligned glyphs": dict(report["ink-aligned"].most_common()),
               "inline images not found": report["inline images not found"],
               "pictures set as text": report["pictures set as text"], "fonts": report["fonts"],
               "embedded glyph conflicts": report["embedded glyph conflicts"], "text runs": report["runs"],
               "explicit spaces": report["explicit spaces"], "single-string runs": report["single-string runs"], "position error (pt)": report["layout"], "worst runs": report["worst runs"],
               "p98 re-coded": report["p98 re-coded"], "p98 example without code": report["p98 example without code"],
               "characters missing from their font": check_coverage(report)}
    (V / "build_report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    import sys
    for v in sys.argv[1:] or list(VARIANTS):
        run(v)
