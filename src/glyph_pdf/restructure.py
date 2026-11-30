"""glyph-2026.pdf: the 2002 guide's content as a structured Typst document - the same data, none of the 2002
layout tweaks: real headings (PDF bookmarks, a generated contents page), flowing paragraphs at regular tracking,
real bold faces instead of Word's synthetic bold, the component tables as Typst tables (repeating header) with the
guide's own glyph pictures, the 2005 appendix, and the two guides (scans in glyph.pdf) as their born-digital
source pages.

Sources, all from glyph.pdf: the text as decoded for glyph-2002-accessible.pdf
(glyph_pdf.typeset.page_parts: Type3 glyphs through decisions/glyph2002_glyphs.json), the table rows of
build/glyph2002.json (glyph_pdf.extract), p. 98 parsed from its own text layer, pictures and scans
as stored in the PDF (stencil masks turned into ink-on-transparent PNGs, upside-down ones turned upright);
the guides from Kai_Guide.pdf / Song_Guide.pdf.

Text rules: a line's characters are joined as set; Word positioned rather than typed some spaces, so a space is
restored only between two ASCII characters more than 0.2 em apart ("ISO 10646", "(541E) {部件"); a paragraph's
lines are joined directly (a space only between two ASCII characters). Paragraphs: a number ("1.") or roman
numeral ("i.") run opens one, a "(註" line opens a note, a vertical gap > 24 pt or a heading closes one.

    python -m glyph_pdf.restructure    -> build/glyph-2026.pdf
        (source build/modern2026/main.typ + content.json, the content model it renders;
         pictures in build/img2026/)
"""

from __future__ import annotations

import collections
import hashlib
import json
import re
import subprocess

from . import inputs, typeset as T
from .extract import PDF, GLYPHS, OUT as DATA, _row_boxes, bitmap_hash
from .paths import DECISIONS as DECISIONS_DIR, source_date

ROOT = T.OUT
SRC = ROOT / "modern2026"
IMG = ROOT / "img2026"
PDF_OUT = ROOT / "glyph-2026.pdf"
FRONT = [1, 2, 3, 4, 5]          # cover, contents, 序言 (3-4), 鳴謝 (5)
PARTS = {6: "kai_guide", 13: "kai", 52: "song_guide", 59: "song"}
GUIDE_PAGES = {"kai_guide": "Kai_Guide.pdf", "song_guide": "Song_Guide.pdf"}   # the guides themselves: their
                                                                                # born-digital sources, pp. 1-6


def s(v):
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


# ---------------------------------------------------------------------------------------------------------------- text
SPACE_EM = {"tnr": 0.12, "tnrb": 0.12}       # extra gap (em, beyond the line's median) that is a space; else 0.4
SPACE_DEFAULT = 0.4                          # (justified CJK-font lines letter-space Latin by up to ~0.3 em)
SPACE_REVIEWED = {"ExtensionA": "Extension A"}   # read case by case (gap +0.23 em, inside the letter-spacing range;
                                                 # a word boundary in the name of ISO 10646's Extension A)
DECISIONS = []                               # every space restored or added by review: the paper trail


def lines_of(runs, x_min=-1, x_max=1e9, y_min=-1, y_max=1e9, where="", inline=()):
    """Runs within a box -> [(y, x, size, family, text)] per baseline (baselines within 0.6 pt are one line: fonts
    change mid-line), characters in x order. Word positioned some spaces instead of typing them: one is restored
    between two ASCII characters (not after an opening or before a closing bracket) whose gap exceeds the line's
    median gap (Word letter-spaced justified lines) by SPACE_EM of the font; SPACE_REVIEWED adds reviewed ones.
    Each is logged in DECISIONS. inline: [(x, top, bottom, token)] pictures set in the text: each joins the line
    whose baseline it spans, at its x, as its token character."""
    pts = sorted((y, x, ch, fam, size) for fam, size, y, _, cs in runs for ch, x in cs
                 if x_min <= x < x_max and y_min <= y < y_max)
    groups = []
    for p in pts:
        if groups and p[0] - groups[-1][-1][0] < 0.6:
            groups[-1].append(p)
        else:
            groups.append([p])
    for x, top, bottom, tok in inline:
        g = next((g for g in groups if top - 1 <= g[0][0] <= bottom + 3), None)
        if g is None:
            groups.append(g := [])
        g.append((g[0][0] if g else bottom, x, tok, "pic", 1.0))
    out = []
    for g in groups:
        cs = sorted(g, key=lambda p: p[1])
        gaps = [b[1] - a[1] - (0 if a[3] == "pic" else T._advance(a[3], a[2]) * a[4]) for a, b in zip(cs, cs[1:])]
        med = sorted(gaps)[len(gaps) // 2] if gaps else 0.0
        text = cs[0][2]
        for a, b, gap in zip(cs, cs[1:], gaps):
            extra = (gap - med) / b[4]
            if b[2] != " " and a[2] != " " and a[2].isascii() and b[2].isascii() and a[2] not in "([{" \
                    and b[2] not in ")]}" and extra > SPACE_EM.get(a[3], SPACE_DEFAULT):
                text += " "
                DECISIONS.append({"where": where, "between": a[2] + b[2], "extra_em": round(extra, 3),
                                  "font": a[3], "rule": "gap"})
            text += b[2]
        for k, v in SPACE_REVIEWED.items():
            if k in text:
                text = text.replace(k, v)
                DECISIONS.append({"where": where, "between": k, "now": v, "rule": "reviewed"})
        text = re.sub(" +", " ", text).strip()
        fams = collections.Counter(c[3] for c in cs if c[2].strip() and c[3] != "pic") or {"pic": 1}
        out.append((cs[0][0], cs[0][1], max(c[4] for c in cs), collections.Counter(fams).most_common(1)[0][0], text))
    return out


def join_lines(parts):
    out = ""
    for p in parts:
        if out and out[-1].isascii() and out[-1].isalnum() and p[:1].isascii() and p[:1].isalnum():
            out += " "
        out += p
    return out


def prose(pages_runs):
    """序言 and 鳴謝 (pp. 3-5) -> blocks: ("h1"|"h2", text) / ("num"|"roman", label, text) / ("note"|"par", text),
    with ("page", n) where the original's page n begins; a block the original carries over a page is split there
    (its continuation has no label)."""
    blocks, cur, last_y = [], None, None
    for pno in (3, 4, 5):
        if pno > 3:
            blocks.append(("page", pno))
            if cur is not None:
                cur = [cur[0], None, []]; blocks.append(cur)
        for y, x, size, fam, text in lines_of(pages_runs[pno], where=f"p{pno}"):
            new_page = last_y is None or y < last_y
            gap = None if new_page else y - last_y
            last_y = y
            if fam.endswith("b"):                           # bold: a heading
                blocks.append(("h1" if size > 16 else "h2", text)); cur = None
                continue
            m = re.match(r"^(\d+\.|[ivx]+\.)\s*(.*)$", text)
            if m and x < 105:
                kind = "num" if m.group(1)[0].isdigit() else "roman"
                cur = [kind, m.group(1), [m.group(2)] if m.group(2) else []]; blocks.append(cur)
            elif text.startswith("(註"):
                cur = ["note", None, [text]]; blocks.append(cur)
            elif cur is None or (gap is not None and gap > 24):
                cur = ["par", None, [text]]; blocks.append(cur)
            else:
                cur[2].append(text)
    return [b if isinstance(b, tuple) else (b[0], b[1], join_lines(b[2])) for b in blocks if isinstance(b, tuple) or b[2]]


# ------------------------------------------------------------------------------------------------------------ pictures
def page_pictures(doc, pno):
    """xref -> (fill, flip_y) of its first drawing on the page."""
    page = doc[pno - 1]
    fills, seen, out = T._image_fills(doc, page), collections.Counter(), {}
    for info in page.get_image_info(xrefs=True):
        x = info["xref"]
        k = seen[x]; seen[x] += 1
        if x and x not in out:
            out[x] = (fills[x][k] if k < len(fills[x]) else (0.0, 0.0, 0.0), info["transform"][3] < 0,
                      info["bbox"])
    return out


def ink_png(doc, xref, fill, flip_y, cache={}):
    """The picture as the reader saw it, as a file: a stencil mask -> black ink on transparent (painted in black: the
    painted samples; painted in white over a black square, as the 例字 are: the unpainted ones), turned upright;
    other images as stored, turned upright."""
    import pymupdf
    key = (doc.name, xref, fill, flip_y)
    if key in cache:
        return cache[key]
    pm = pymupdf.Pixmap(doc, xref)
    if "/ImageMask true" in doc.xref_object(xref):
        alpha = pm.samples if sum(fill) < 1.5 else pm.samples.translate(bytes(range(255, -1, -1)))
        la = bytearray(2 * len(alpha)); la[1::2] = alpha
        pm = pymupdf.Pixmap(pymupdf.csGRAY, pm.width, pm.height, bytes(la), True)
    elif pm.colorspace and pm.colorspace.n not in (1, 3):
        pm = pymupdf.Pixmap(pymupdf.csRGB, pm)
    if flip_y:
        rows = [pm.samples[i * pm.stride:(i + 1) * pm.stride] for i in range(pm.height)]
        pm = pymupdf.Pixmap(pm.colorspace, pm.width, pm.height, b"".join(reversed(rows)), pm.alpha)
    data = pm.tobytes("png")
    name = f"/img2026/{hashlib.sha1(data).hexdigest()[:16]}.png"
    path = ROOT / name[1:]
    if not path.exists():
        path.write_bytes(data)
    cache[key] = name
    return name


# -------------------------------------------------------------------------------------------------------------- tables
def table_rows(doc, gmap, table, pages_runs):
    """glyph2002.json's rows of one table, with their pictures as files and their notes as text (from the decoded
    runs, so the ASCII space rule applies; notes' inline pictures in place)."""
    rows = json.loads((DATA).read_text(encoding="utf-8"))[table]
    out, pics, bounds = [], {}, {}
    for pno in sorted({r["page"] for r in rows}):
        page = doc[pno - 1]
        pics[pno] = page_pictures(doc, pno)
        anchors = sorted((y, int("".join(ch for ch, _ in cs))) for fam, size, y, _, cs in pages_runs[pno]
                         if fam == "helv" and cs[0][1] < 80 and "".join(ch for ch, _ in cs).isdigit())
        boxes = _row_boxes(page)
        for i, (y, serial) in enumerate(anchors):
            box = [b for b in boxes if b[0] <= y < b[1]]
            if box:
                bounds[(pno, serial)] = min(box, key=lambda b: b[1] - b[0])
            else:
                bounds[(pno, serial)] = ((anchors[i - 1][0] + y) / 2 if i else y - 30,
                                         (anchors[i + 1][0] + y) / 2 if i + 1 < len(anchors) else y + 30)
    for r in rows:
        lo, hi = bounds[(r["page"], r["serial"])]
        pp = pics[r["page"]]
        pic = lambda x: ink_png(doc, x, pp[x][0], pp[x][1])
        inl = [(b[0], b[1], b[3], chr(0xF0000 + i)) for i, (x, (_, _, b)) in enumerate(pp.items())
               if 360 <= b[0] < 535 and lo <= (b[1] + b[3]) / 2 < hi]
        tokens = {tok: pic(x) for (x, (_, _, b)), tok in zip(
            [(x, v) for x, v in pp.items() if 360 <= v[2][0] < 535 and lo <= (v[2][1] + v[2][3]) / 2 < hi],
            [t[3] for t in inl])}
        text = ""
        for y, x, _, _, t in lines_of(pages_runs[r["page"]], 360, 535, lo, hi,
                                      where=f"{table} {r['serial']} (p{r['page']})", inline=inl):
            # a sentence ending a line ends a note: the next starts a new line
            text = text + "\n" + t if text.endswith("。") else join_lines([text, t]) if text else t
        notes = []
        for part in re.split("([\U000F0000-\U000F00FF])", text):
            if part in tokens:
                notes.append(("img", tokens[part]))
            elif part:
                notes.append(("text", part))
        # "……": pictures of "…" after the examples (glyph2002.json examples_more_imgs; every one the same picture)
        more = "…" * len(r.get("examples_more_imgs", [])) + "".join(
            gmap.get(bitmap_hash(doc, g[2]), {}).get("char", "") for g in r["examples_more"])
        out.append({"page": r["page"], "serial": r["serial"], "strokes": r["strokes"],
                    "component": {"img": pic(r["comp_img"][0]) if r["comp_img"] else None, "code": r["comp_code"]},
                    "examples": [{"char": chr(int(e["ucs"], 16)), "ucs": e["ucs"], "star": e["star"],
                                  "code": e["code"], "img": pic(e["img"][0]) if e["img"] else None}
                                 for e in r["examples"]],
                    "more": more, "notes": notes, "gb": r["gb"]})
    return out


def appendix(doc, pages_runs):
    """p. 98: intro, the six rows (examples are text there, not pictures), the note, the review date."""
    page = doc[97]
    pp = page_pictures(doc, 98)
    words = []                    # (x, y, text, font) - split at spaces and "*" (kept as a flag on the word before)
    for sp in page.get_texttrace():
        w = []
        for c in list(sp["chars"]) + [(32, 0, (0, 0), None)]:
            if w and c[3] is not None and abs(c[2][1] - w[-1][2][1]) > 2:     # a new line inside the span
                words.append([w[0][2][0], w[0][2][1], "".join(chr(k[0]) for k in w), sp["font"], False]); w = []
            if c[0] in (32, 42) or c[3] is None:
                if w:
                    words.append([w[0][2][0], w[0][2][1], "".join(chr(k[0]) for k in w), sp["font"], c[0] == 42])
                w = []
            else:
                w.append(c)
    anchors = sorted((y, int(t)) for x, y, t, f, _ in words if f.endswith("ArialMT") and x < 70 and t.isdigit())
    rows = []
    runs98 = pages_runs[98]
    for i, (y, serial) in enumerate(anchors):
        lo, hi = y - 18, (anchors[i + 1][0] - 18 if i + 1 < len(anchors) else y + 22)
        inrow = [w for w in words if lo <= w[1] < hi]
        ucs = sorted((w for w in inrow if w[3].startswith("TimesNewRoman") and w[0] > 140
                      and re.fullmatch(r"[0-9A-F]{4,5}", w[2]) and not re.fullmatch(r"[01]{4}", w[2])), key=lambda w: w[0])
        bits = [w for w in inrow if w[3].startswith("TimesNewRoman") and w[0] > 140 and re.fullmatch(r"[01]{4}", w[2])]
        comp_bits = [w[2] for w in inrow if w[3].startswith("TimesNewRoman") and w[0] < 140 and re.fullmatch(r"[01]{4}", w[2])]
        examples = []
        for u in ucs:
            b = min((b for b in bits if b[1] > u[1]), key=lambda b: (abs(b[0] - u[0]), b[1] - u[1]), default=None)
            examples.append({"char": chr(int(u[2], 16)), "ucs": u[2], "star": u[4], "code": b[2] if b else None})
        more = "".join(ch for fam, size, yy, _, cs in runs98 if lo <= yy < hi and round(size) == 18
                       for ch, x in cs if ch == "…")[:2]
        strokes = [int(w[2]) for w in inrow if w[3].endswith("ArialMT") and 110 < w[0] < 140 and w[2].isdigit()]
        gb = [int(w[2]) for w in sorted(inrow, key=lambda w: w[1]) if w[3].endswith("ArialMT") and w[0] > 520]
        notes = [t for _, _, _, _, t in lines_of(runs98, 350, 520, lo, hi, where=f"appendix {serial} (p98)")]
        comp = [x for x, (_, _, b) in pp.items() if b[0] < 110 and lo <= (b[1] + b[3]) / 2 < hi]
        rows.append({"page": 98, "serial": serial, "strokes": strokes[0] if strokes else None,
                     "component": {"img": ink_png(doc, comp[0], pp[comp[0]][0], pp[comp[0]][1]) if comp else None,
                                   "code": comp_bits[0] if comp_bits else None},
                     "examples": examples, "more": more, "notes": [("text", join_lines(notes))] if notes else [],
                     "gb": gb})
    intro = join_lines([t for y, x, size, fam, t in lines_of(runs98, y_min=140, y_max=200, where="appendix intro")
                        if round(size) == 12])
    tail = [t for y, x, size, fam, t in lines_of(runs98, y_min=490, where="appendix note")]
    head = [t for y, x, size, fam, t in lines_of(runs98, y_min=220, y_max=245, where="appendix head") if round(size) == 9]
    return {"intro": intro, "header": head, "rows": rows, "tail": tail}


# --------------------------------------------------------------------------------------------------------- the guides
LABEL = re.compile(r"^\d+(\.\d+)*\.?$")
PITCH = 19.0                                         # the guides' line pitch (pt): 12 pt text, Word's single spacing
PICTURE_CHARS = json.loads((DECISIONS_DIR / "guide_pictures.json").read_text(encoding="utf-8"))  # picture sha256 -> char


def guide_content(name):
    """A guide (Kai_Guide.pdf / Song_Guide.pdf, the born-digital pages glyph.pdf has as scans) as structure: its title,
    numbered items (label, depth, paragraphs), footnotes. Every character comes from the PDF's text: duplicates drawn
    to fake bold (the Kai guide draws bold text four times, offset) are one bold character; smaller raised characters
    are footnote marks; the page number and the footnote rule are page furniture; pictures in the text (exhibits)
    stay in place; text in a drawn frame (the boxed column names) is boxed. A paragraph is a run of lines in the text
    column; a line ending short of the column's right edge ends it."""
    import pymupdf
    g = pymupdf.open(inputs.path(name))
    items, notes, title, cur = [], [], [], None
    for pi, page in enumerate(g):
        if pi:                                      # the original's page break: the item in progress continues
            items.append({"page": pi + 1})
            if cur is not None:
                cur = {"label": "", "depth": cur["depth"], "paras": [], "short": cur["short"], "cont": True}
                items.append(cur)
        H = page.rect.height
        rule = min((d["rect"].y0 for d in page.get_drawings() if d["rect"].width > 100 and d["rect"].height < 2
                    and d["rect"].y0 > H * 0.7), default=H)
        frames = [d["rect"] for d in page.get_drawings() if "s" in d["type"] and 8 < d["rect"].height < 25 and d["rect"].width < 200]
        pts, seq = [], 0
        for sp in page.get_texttrace():
            bold = "Bold" in sp["font"]
            ital = "Italic" in sp["font"] or bool(sp["flags"] & 2)
            for c in sp["chars"]:
                if c[0] in (0, 0xFFFD):
                    continue
                seq += 1                           # drawing order = reading order (Word overlaps some origins)
                pts.append({"x": c[2][0], "y": c[2][1], "ch": T.guide_char(chr(c[0])), "size": sp["size"], "bold": bold, "ital": ital,
                            "x1": c[3][2], "seq": seq})
        keep, near = [], collections.defaultdict(list)   # fake bold: the same character again within 1.2 pt
        for q in pts:
            dup = next((k for k in near[q["ch"]] if abs(k["x"] - q["x"]) < 1.2 and abs(k["y"] - q["y"]) < 1.2), None)
            if dup is None:
                near[q["ch"]].append(q)
            if dup:
                dup["bold"] = dup["bold"] or q["ch"].strip() != ""
                dup["n"] = dup.get("n", 1) + 1
            else:
                keep.append(q)
        for k in keep:                              # drawn more than twice: fake bold
            k["bold"] = k["bold"] or k.get("n", 1) > 2
        pts = [k for k in keep if k["y"] < H - 50]  # the page number
        body = sorted(k["size"] for k in pts if k["ch"].strip())
        main = body[len(body) // 2] if body else 12
        pics = []
        for info in page.get_image_info(xrefs=True):     # pictures in the text: joined to the line they overlap below
            b = info["bbox"]
            ch = PICTURE_CHARS.get(hashlib.sha256(g.xref_stream_raw(info["xref"])).hexdigest(), {}).get("char") if info["xref"] else None
            if ch:                                       # a picture standing for a character (decisions/guide_pictures.json)
                pts.append({"x": b[0], "y": b[3] - 1, "ch": ch, "size": main, "bold": False, "ital": False, "x1": b[2],
                            "pic_char": True})
                continue
            pics.append({"x": b[0], "y": b[3], "top": b[1], "ch": "￼", "size": main, "bold": False, "ital": False,
                         "x1": b[2], "img": _guide_picture(g, page, info)})
        for k in pts + pics:
            k["sup"] = k["ch"].strip() != "" and k["size"] < main * 0.75 and k["ch"] != "￼"
            k["boxed"] = any(f.x0 - 1 <= k["x"] <= f.x1 and f.y0 - 1 <= k["y"] <= f.y1 + 2 for f in frames)
        lines = []                                  # baselines; a raised mark joins the line below it
        for k in sorted([k for k in pts if not k["sup"]], key=lambda k: k["y"]):
            if lines and abs(k["y"] - lines[-1][0]["y"]) < 3:
                lines[-1].append(k)
            else:
                lines.append([k])
        for k in (k for k in pts if k["sup"]):
            ln = min((l for l in lines if 0 <= l[0]["y"] - k["y"] < 9), key=lambda l: l[0]["y"] - k["y"], default=None)
            if ln is None:
                lines.append([k])
            else:
                ln.append(k)
        for k in pics:                              # the line whose characters' middle is nearest the picture's
            mid = (k["top"] + k["y"]) / 2
            ln = min(lines, key=lambda l: abs(l[0]["y"] - 0.35 * main - mid), default=None)
            if ln is None or abs(ln[0]["y"] - 0.35 * main - mid) > main:
                lines.append([dict(k, y=k["y"] - 1)])
            else:
                ln.append(k)
        lines.sort(key=lambda l: l[0]["y"])
        right = max((max(k["x1"] for k in l) for l in lines if l[0]["y"] < rule), default=500)
        prev_y = None                               # the previous body line's baseline: a gap of 2 lines = a blank line
        for l in lines:
            # reading order: text by drawing order; a picture (or a picture standing for a character) before the
            # first character drawn to its right
            text = sorted((k for k in l if "seq" in k), key=lambda k: k["seq"])
            for k in sorted((k for k in l if "seq" not in k), key=lambda k: k["x"]):
                i = next((j for j, t in enumerate(text) if t["x"] > k["x"] + 1), len(text))
                text.insert(i, k)
            l[:] = text
            if not any(k["ch"].strip() for k in l):
                continue
            y = l[0]["y"]
            end = max(k["x1"] for k in l)
            if pi == 0 and max(k["size"] for k in l) > main * 1.2:     # the title lines
                title.append(_segments(l))
                continue
            if y > rule:                                               # footnotes
                if l[0]["sup"] or (notes and False):
                    lab = "".join(k["ch"] for k in l if k["sup"])
                    notes.append({"label": lab, "segs": _segments([k for k in l if not k["sup"]]), "page": pi + 1})
                elif notes:
                    notes[-1]["segs"] += _segments(l)
                continue
            blank = prev_y is not None and y - prev_y > 1.6 * PITCH
            prev_y = y
            lab_chars = [k for k in l if k["x"] < 110 and k["ch"].strip()]
            lab = "".join(k["ch"] for k in lab_chars)
            rest = [k for k in l if k["x"] >= 110 or not k["ch"].strip() and k["x"] >= 100]
            if lab and LABEL.match(lab):
                cur = {"label": lab, "depth": lab.rstrip(".").count(".") + 1, "paras": [_segments(rest)] if rest else [],
                       "short": end < right - 24, "blank": blank}
                items.append(cur)
                continue
            if cur is None:
                cur = {"label": "", "depth": 0, "paras": [], "short": True}
                items.append(cur)
            segs = _segments(l)
            if not cur["paras"] or cur["short"]:
                cur["paras"].append(segs)
            else:
                cur["paras"][-1] = _join(cur["paras"][-1], segs)
            cur["short"] = end < right - 24
    for it in items:
        it.pop("short", None)
    items = [it for it in items if not it.get("cont") or it["paras"]]     # a continuation with nothing to continue
    return {"title": title, "items": items, "notes": notes}


def _guide_picture(g, page, info):
    x = info["xref"]
    if x:
        return "/" + T._save_image(g, x, {}, flip_y=info["transform"][3] < 0)
    blk = next(k for k in page.get_text("dict")["blocks"] if k["type"] == 1 and all(abs(p - q) < 0.5 for p, q in zip(k["bbox"], info["bbox"])))
    return "/" + T._save_bytes(blk["image"], blk.get("ext", "png"), flip_y=info["transform"][3] < 0)


def _segments(chars):
    """Characters of a line -> styled segments [kind, text-or-picture, style] (style: b bold, i italic, s raised mark,
    x boxed); runs of spaces become one."""
    out = []
    for k in chars:
        if k.get("img"):
            out.append(["img", k["img"], ""]); continue
        st = ("b" if k["bold"] else "") + ("i" if k["ital"] else "") + ("s" if k["sup"] else "") + ("x" if k["boxed"] else "")
        if out and out[-1][0] == "t" and out[-1][2] == st:
            out[-1][1] += k["ch"]
        else:
            out.append(["t", k["ch"], st])
    for o in out:
        if o[0] == "t":
            o[1] = re.sub(r" +", " ", o[1])
    if out and out[0][0] == "t":
        out[0][1] = out[0][1].lstrip()
    if out and out[-1][0] == "t":
        out[-1][1] = out[-1][1].rstrip()
    return [o for o in out if o[0] == "img" or o[1]]


def _join(a, b):
    """Two lines of a paragraph: CJK lines join directly; a space only between two ASCII letters or digits."""
    if a and b and a[-1][0] == "t" and b[0][0] == "t" and a[-1][1][-1:].isascii() and a[-1][1][-1:].isalnum() \
            and b[0][1][:1].isascii() and b[0][1][:1].isalnum():
        b = [["t", " " + b[0][1], b[0][2]]] + b[1:]
    if a and b and a[-1][0] == "t" and b[0][0] == "t" and a[-1][2] == b[0][2]:
        return a[:-1] + [["t", a[-1][1] + b[0][1], a[-1][2]]] + b[1:]
    return a + b


# ---------------------------------------------------------------------------------------------------------------- typst
LIB = r'''// fonts: glyph-2026 may use whatever is installed. Each role names the font it was made with first (the inputs:
// DynaFont's HK-standard faces, Times New Roman, Helvetica), then fallbacks, Hong Kong forms before Taiwan forms;
// Latin before CJK, for Latin only (not Typst's own Libertinus: it would take punctuation such as U+2010 from the CJK
// font; Typst falls back to it last anyway)
#let latin = ("Times New Roman", "Tinos", "Liberation Serif", "TeX Gyre Termes", "Nimbus Roman")
#let sans = ("Helvetica", "Helvetica Neue", "Arial", "Arimo", "Liberation Sans", "Nimbus Sans", "DejaVu Sans")
#let song = ("DFHKStdSong-B5", "DFPHKNewStdSong-B5", "Noto Serif HK", "Source Han Serif HK", "AR PL UMing HK",
             "Noto Serif TC", "Source Han Serif TC", "Songti TC", "PMingLiU", "TW-Sung")
#let kai = ("DFPHKNewStdKai-B5", "DFPHKStdKai-B5", "DFHKStdKai-B5", "AR PL UKai HK", "TW-Kai", "DFKai-SB", "BiauKai",
            "Kaiti TC", ..song)
#let with-latin(cjk) = (..latin.map(n => (name: n, covers: "latin-in-cjk")), ..cjk)
#let body-font = with-latin(song)
#let bold-font = with-latin(song)
// bold: the HK-standard faces have one weight, so their bold is faux - CJK stroked 0.02 em, as the guides' sources draw
// theirs - while Latin takes Times New Roman's real bold, as Word set mixed text
#let cjk = regex("[\\p{Han}\u{2E80}-\u{2FDF}\u{3000}-\u{303F}\u{FE30}-\u{FE4F}\u{FF00}-\u{FFEF}]+")
#let faux-bold(body) = { show cjk: it => text(stroke: 0.02em + black, it); body }
#let bold(body, ..args) = text(font: bold-font, weight: "bold", ..args, faux-bold(body))
#let kai-font = with-latin(kai)   // the notes: inline text
#let code-font = sans
#set document(title: "香港電腦漢字楷體字形參考指引 / 香港電腦漢字宋體(印刷體)字形參考指引", author: "香港特別行政區政府 資訊科技署與法定語文事務署")
// pages: the original's pagination. Every original page is a page here; the guides and the tables are numbered from
// 1 each, the other pages not at all (as printed). One text width (2.2 cm side margins) throughout; the guide pages
// take the source's vertical text box and pitch, so each original page's content fits its page.
#let numbered-footer = context align(center, text(size: 9pt, counter(page).display()))
#let plain-page = (paper: "a4", margin: (x: 2.2cm, top: 2.2cm, bottom: 2.4cm), footer: none)
#let guide-page = (paper: "a4", margin: (x: 2.2cm, top: 72pt, bottom: 72pt), footer: numbered-footer)
#let table-page = (paper: "a4", margin: (x: 2.2cm, top: 2.2cm, bottom: 2.4cm), footer: numbered-footer)
#set page(..plain-page)
#show outline.entry: it => link(it.element.location(), it.body())   // the original's contents lists no page numbers
#set text(font: body-font, size: 12pt, lang: "zh", region: "hk")
#set par(justify: false, leading: 0.85em, spacing: 1.3em)
#show heading: set text(font: bold-font, weight: "bold")
#show heading: it => faux-bold(it)
#show heading.where(level: 1): it => { pagebreak(weak: true); align(center, text(size: 18pt, it)); v(1em) }
#show heading.where(level: 2): set text(size: 14pt)
#show link: underline
#let np(label, body) = grid(columns: (2.2em, 1fr), column-gutter: 0.3em, label, body)
#let ri(label, body) = pad(left: 2.2em, grid(columns: (2.4em, 1fr), column-gutter: 0.3em, label, body))
#let note(body) = pad(left: 2.2em, body)
#let code(t, star: false) = text(font: code-font, size: 6pt, t + if star { super("*") })
#let pic(path, h, alt) = box(image(path, height: h, alt: alt))
// glyph lockups - one component for every glyph over its codes (部件, 例字, the appendix's examples set as text): the
// glyph fills a size x size em box, as a picture of the em box or as a character set from ascender to descender
// (DFHKStdSong-B5's: 820 and 204 of 1024 units, 1 em; fixed, so a fallback font sits alike), so pictures and text sit
// alike; the codes stack beneath at the same spacing
#let example-font = song
#let glyph-box(g, size) = box(width: size, height: size,
  if "img" in g { image(g.img, width: size, height: size, alt: g.at("alt", default: none)) }
  else { text(font: g.at("font", default: example-font), size: size, top-edge: 0.80078125em, bottom-edge: -0.19921875em, g.ch) })
#let lockup(g, size, codes, width: auto) = box(width: width, align(center, stack(spacing: 2pt,
  ..if g != none { (glyph-box(g, size),) }, ..codes)))
#let ex(g, ucs, star, bits) = lockup(g, 15pt, (code(ucs, star: star), code(if bits == none { "" } else { bits })), width: 2.35em)
#let comp(g, bits) = align(center, lockup(g, 16pt, (code(bits),)))
#let notes(..items) = { set par(justify: false); text(font: kai-font, size: 8pt, items.pos().map(i => if type(i) == str { i.split("\n").join(linebreak()) } else { pic(i.img, 1.1em, "部件") }).join()) }
#let gbc(g) = text(font: code-font, size: 7pt, g.map(str).join(linebreak()))
// the guides: their own families (current releases). Bold: faux, as above - the Song guide's DFHKStdSong-B5, the Kai
// guide's DFPHKNewStdKai-B5 (no HK-standard Kai has a bold face; DFKaiXBold-B5 follows Taiwan's forms); the Kai
// source's own bold is its regular face drawn 4 times 0.24 pt apart (0.02 em at its 12 pt)
#let guide-font = (kai: with-latin(("DFPHKStdKai-B5", ..kai)),
                   song: with-latin(song))
#let guide-bold = (kai: (font: with-latin(kai), weight: "bold"), song: (font: with-latin(song), weight: "bold"))
#let gb(g, t) = text(..guide-bold.at(g), faux-bold(t))
#let gx(t) = box(stroke: 0.5pt, inset: (x: 1.5pt, y: 2pt), outset: (y: 1pt), t)
#let gp(path) = box(baseline: 12%, image(path, height: 1.05em))
#let guide-title(g, zh, en) = align(center, block(below: 2em, { text(..guide-bold.at(g), size: 18pt, faux-bold(zh)); linebreak(); v(0.4em); set text(size: 13pt); en.join(linebreak()) }))
// a guide item as the source sets it: label at the margin, text 45 pt in at every depth, 12 pt text. The source's
// pitch is 19 pt; Word also compresses punctuation at line ends, so a few of its lines hold more than Typst's: an 18 pt
// pitch keeps each source page's lines on one page
#let gpitch = 18pt
#let gsize = (kai: 12pt, song: 11.25pt)                   // the sources' text sizes
#let gi(label, paras) = grid(columns: (45pt, 1fr), label, paras.join(parbreak()))
#let guide-text(g, body) = {
  set text(font: guide-font.at(g), size: gsize.at(g), top-edge: 0.8em, bottom-edge: -0.2em,   // a 1 em line box
           cjk-latin-spacing: none)                    // the source types its own spaces between Han and Latin
  let gap = gpitch - gsize.at(g)
  set par(leading: gap, spacing: gap, justify: false)
  set block(spacing: gap)
  show heading: set text(font: guide-font.at(g), weight: "regular", size: gsize.at(g))
  show heading.where(level: 2): it => block(above: gap, below: gap, sticky: true, it.body)
  body
}
#let gnotes(notes) = { v(1fr); line(length: 30%, stroke: 0.5pt); set text(size: 9pt)
  for (l, b) in notes { grid(columns: (1.6em, 1fr), super(l), b) } }
#let table-title(t) = align(center, block(below: 1em, bold(size: 14pt, t)))
#let parts-table(rows, kai: true) = {
  set text(size: 8pt)
  set par(leading: 0.5em)
  set table.cell(breakable: false)      // a row stays on one page
  // the text width: 序號 and 筆畫數 alike at 24 pt (their headers on one line), 部件 (a square glyph) and GB組/序號 at
  // 36 pt, 例字 180 pt (nine 2.35 em lockups, or eight and the "……"), 附註 the rest (~170 pt, the original's 171)
  table(columns: (24pt, 36pt, 24pt, 180pt, 1fr, 36pt), inset: 4pt, stroke: 0.4pt + luma(120),
    align: (center + horizon, center + horizon, center + horizon, left + horizon, left + horizon, center + horizon),
    table.header(..("序號", "部件", "筆畫數", "例字", "附註", "GB組/序號").map(h => table.cell(
      fill: luma(235), inset: (x: 2pt, y: 5pt), align: center + horizon,
      bold(size: 6.5pt, cjk-latin-spacing: none, h)))),
    table.hline(y: 1, stroke: 0.9pt + luma(80)),
    ..rows.flatten())
}
'''


def seg_expr(segs, g):
    """Styled segments -> a Typst content expression."""
    parts = []
    for kind, v, st in segs:
        if kind == "img":
            parts.append(f"gp({s(v)})")
            continue
        e = s(v)
        if "i" in st:
            e = f"emph({e})"
        if "b" in st:
            e = f'gb("{g}", {e})'
        if "s" in st:
            e = f"super({e})"
        if "x" in st:
            e = f"gx({e})"
        parts.append(e)
    return "[]" if not parts else parts[0] if len(parts) == 1 and parts[0].startswith(("[", "gp", "emph", "gb", "super", "gx")) else "(" + ", ".join(parts) + ",).join()"


def plain(segs):
    return "".join(v for k, v, _ in segs if k == "t")


def guide_typst(c, g):
    """A guide's content (guide_content) as Typst, set in its own families."""
    out = [f'#guide-text("{g}")[']
    zh = [t for t in c["title"] if any(ord(ch) > 0x2E80 for ch in plain(t))]
    en = [t for t in c["title"] if t not in zh]
    out.append(f'#guide-title("{g}", {seg_expr(zh[0], g) if zh else "[]"}, ({", ".join(s(plain(t)) for t in en)},))')
    def notes_of(page):
        ns = [n for n in c["notes"] if n["page"] == page]
        return ["#gnotes((" + "".join(f'({s(n["label"])}, {seg_expr(n["segs"], g)}), ' for n in ns) + "))"] if ns else []
    page = 1
    for it in c["items"]:
        if "page" in it:                          # the original's page break, its footnotes at the foot
            out += notes_of(page) + ["#pagebreak()"]
            page = it["page"]
            continue
        paras = [seg_expr(p, g) for p in it["paras"]]
        if it.get("blank"):                       # the source leaves a blank line here
            out.append("#v(gpitch)")
        if it["depth"] == 1 and not it.get("cont"):
            head = seg_expr(it["paras"][0], g) if it["paras"] else "[]"
            out.append(f'#heading(level: 2, gi(gb("{g}", {s(it["label"])}), ({head},)))')
            paras = paras[1:]
            if paras:
                out.append(f'#gi([], ({", ".join(paras)},))')
        elif paras:                               # a carried-over item has no label
            out.append(f'#gi({"[]" if it.get("cont") else s(it["label"])}, ({", ".join(paras)},))')
    out += notes_of(page)
    out.append("]")
    return out


def glyph(img, ch):
    """A lockup's glyph: a picture (its character as alt text) or the character itself."""
    return f"(img: {s(img)}, alt: {s(ch)})" if img else f"(ch: {s(ch)})"


def row_cells(r):
    c = r["component"]
    exs = " + ".join(f'ex({glyph(e.get("img"), e["char"])}, {s(e["ucs"])}, '
                     f'{"true" if e["star"] else "false"}, {s(e["code"]) if e["code"] else "none"})' for e in r["examples"])
    more = f' + text(size: 10pt, {s(r["more"])})' if r["more"] else ""
    notes = ", ".join(s(t) if k == "text" else f"(img: {s(t)})" for k, t in r["notes"])
    return (f'  ([{r["serial"]}], comp({glyph(c["img"], "部件") if c["img"] else "none"}, {s(c["code"] or "")}), '
            f'[{r["strokes"] if r["strokes"] is not None else ""}], [#({exs or "[]"}{more})], [#notes({notes})], '
            f'gbc(({"".join(f"{g}, " for g in r["gb"])}))),')


def build():
    import pymupdf
    inputs.verify(inputs.needed("3"))
    doc = pymupdf.open(PDF)
    gmap = json.loads(GLYPHS.read_text(encoding="utf-8"))
    # the period decode (as glyph-2002-accessible.pdf): fonts and families set as for its build
    T.FAMILIES.clear(); T.FAMILIES.update(T.FAMILIES_PERIOD)
    T.FONT_FILES.clear(); T.FONT_FILES.update(T.FILES_PERIOD)
    for f in (T._font, T._cmap, T._advance, T._ink_center):
        f.cache_clear()
    t3fam = T.classify_type3(doc, gmap)
    report = {"chars": collections.defaultdict(set), "undecoded glyphs": 0, "unmapped fonts": collections.Counter(),
              "drawing items skipped": collections.Counter(), "ink-aligned": collections.Counter(),
              "pictures set as text": [], "embedded glyphs": collections.defaultdict(set), "embedded glyph conflicts": [],
              "fonts": {}, "p98 re-coded": [], "p98 example without code": []}
    pages_runs = {}
    for pno in range(1, len(doc) + 1):
        if pno not in T.SCANS:
            _, pages_runs[pno] = T.page_parts(doc, pno, gmap, t3fam, {}, report, align_ink=False)   # true origins
    for fam in ("pming05", "ming05", "song05", "kai05", "msung05"):     # p. 98's fonts: metrics only, from the
        T.FONT_FILES.setdefault(fam, T.FILES_MODERN["ming"])            # nearest modern face (spacing rule only)
    IMG.mkdir(parents=True, exist_ok=True); SRC.mkdir(parents=True, exist_ok=True)
    content = {
        "cover": [t for _, _, _, _, t in lines_of(pages_runs[1])],
        "contents": [t for _, _, _, _, t in lines_of(pages_runs[2])],
        "prose": prose(pages_runs),
        "parts": {k: [t for _, _, _, _, t in lines_of(pages_runs[p])] for p, k in PARTS.items()},
        "kai": table_rows(doc, gmap, "kai", pages_runs),
        "song": table_rows(doc, gmap, "song", pages_runs),
        "appendix": appendix(doc, pages_runs),
        "space_decisions": DECISIONS,
        "guides": {k: guide_content(f) for k, f in GUIDE_PAGES.items()},
        # the title the original prints above each table, on its first page
        "table_titles": {k: max(lines_of(pages_runs[p + 1]), key=lambda l: (l[2], -l[0]))[4] for p, k in PARTS.items()
                         if k in ("kai", "song")},
    }
    (SRC / "content.json").write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")
    out = [LIB]
    cv = content["cover"]
    out.append("#page(footer: none)[#v(3cm)\n#align(center)[#set text(font: bold-font, weight: \"bold\", size: 20pt)\n#show cjk: it => text(stroke: 0.02em + black, it)\n"
               + "\n\n".join(f"#{s(t)}" for t in cv[:2]) + "]\n#v(1fr)\n#align(center)[#set text(size: 14pt)\n"
               + "\n\n".join(f"#{s(t)}" for t in cv[2:]) + "]\n#v(2cm)]")
    out.append(f'#outline(title: {s(content["contents"][0])}, depth: 1)')
    for b in content["prose"]:
        if b[0] == "page":
            out.append("#pagebreak(weak: true)")
            continue
        if b[0] in ("h1", "h2"):
            out.append(f'#heading(level: {b[0][1]}, {s(b[1])})')
            continue
        kind, label, text = b
        body = linked(text)
        out.append(f"#np({s(label or '')}, {body})" if kind == "num" else f"#ri({s(label or '')}, {body})" if kind == "roman"
                   else f"#note({body})" if kind == "note" else f"#par({body})")
    for p, key in PARTS.items():
        t = content["parts"][key]
        out.append("#set page(..plain-page)              // the part's title page, as in the original: unnumbered")
        out.append(f'#heading(level: 1, {s(t[0] + "　" + "".join(t[1:]))})')
        out.append(f"#set page(..{'guide' if key in content['guides'] else 'table'}-page)\n#counter(page).update(1)   // numbered from 1")
        if key in content["guides"]:
            out.append("// the guide itself, from its born-digital source (glyph.pdf has these pages as scans)")
            out += guide_typst(content["guides"][key], "kai" if key == "kai_guide" else "song")
        else:                                       # one table per original page: the original's pagination
            pages = sorted({r["page"] for r in content[key]})
            for i, pg in enumerate(pages):
                if i:
                    out.append("#pagebreak()")
                else:
                    out.append(f"#table-title({s(content['table_titles'][key])})")
                out.append(f"// p. {pg}\n#parts-table((\n" + "\n".join(row_cells(r) for r in content[key] if r["page"] == pg) + "\n))")
    ap = content["appendix"]
    out.append("#set page(..table-page, footer: none)   // the appendix: the tables' geometry, unnumbered as printed")
    out.append(f'#heading(level: 1, {s("附錄　" + "香港電腦漢字宋體(印刷體)字形基礎部件表(附加表)")})')
    out.append(f'#par({s(ap["intro"])})')
    out.append("#parts-table((\n" + "\n".join(row_cells(r) for r in ap["rows"]) + "\n))")
    for t in ap["tail"]:
        out.append(f"#par({s(t)})")
    (SRC / "main.typ").write_text("\n\n".join(out) + "\n", encoding="utf-8")
    subprocess.run(["typst", "compile", "--root", str(ROOT), "--creation-timestamp", source_date(), *T.font_dir("2026"),
                    "main.typ", str(PDF_OUT)],
                   cwd=SRC, check=True)
    print(PDF_OUT, "rows", len(content["kai"]), len(content["song"]), len(ap["rows"]), "prose blocks", len(content["prose"]))
    return content


def linked(text):
    """A paragraph as a Typst expression, its URLs as links."""
    parts = re.split(r"(https?://[^\s（）)]+)", text)
    if len(parts) == 1:
        return s(text)
    return "(" + ", ".join(f"link({s(p)}, {s(p)})" if p.startswith("http") else s(p) for p in parts if p) + ").join()"


if __name__ == "__main__":
    build()
