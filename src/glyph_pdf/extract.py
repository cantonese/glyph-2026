"""《香港電腦漢字楷體／宋體字形參考指引》 (2002, glyph.pdf): the 基礎部件表 tables, read from the text layer.

Pages 14-51 are the Kai table (楷體字形基礎部件表), pages 60-97 the Song table. Columns: 序號, 部件 (a picture, with
a 4-digit 0/1 code under it), 筆畫數, 例字 (pictures, each with its UCS code, a "*" on some and a 4-digit 0/1 code
under it; "……" when more exist), 附註 (notes), GB組/序號.

Everything but the pictures and the notes is plain Helvetica text and is read as such. The Chinese text (notes, page
headings) is set in Type3 fonts whose glyphs are 1-bit bitmaps with no character map: it is kept here as glyph
references (Type3 font xref, glyph name, CharProc xref) for a later decoding step; nothing is guessed.

    python -m glyph_pdf.extract   -> build/glyph2002.json
"""

from __future__ import annotations

import json
import re

from . import inputs
from .paths import BUILD, DECISIONS

PDF = inputs.path("glyph.pdf")
OUT = BUILD / "glyph2002.json"
GLYPHS = DECISIONS / "glyph2002_glyphs.json"   # bitmap hash -> character (DFKaiShu-W5 / Times New Roman match)
TABLES = {"kai": range(14, 52), "song": range(60, 98)}
PROSE = [1, 2, 3, 4, 5, 6, 13, 52, 59, 98]        # text pages (Type3 bitmap glyphs); pp. 7-12 and 53-58 are scans


def _type3_maps(doc, page):
    """Type3 font name -> (font xref, {code: (glyph name, CharProc xref)})."""
    out = {}
    for f in page.get_fonts(full=True):
        if f[2] != "Type3":
            continue
        obj = doc.xref_object(f[0])
        cp = dict(re.findall(r"/(\w+)\s+(\d+) 0 R", doc.xref_object(int(re.search(r"/CharProcs\s+(\d+) 0 R", obj).group(1)))))
        enc = doc.xref_object(int(re.search(r"/Encoding\s+(\d+) 0 R", obj).group(1)))
        diffs = re.search(r"/Differences\s*\[(.*?)\]", enc, re.S).group(1)
        codes, code = {}, 0
        for tok in re.findall(r"\d+|/\w+", diffs):
            if tok.isdigit():
                code = int(tok)
            else:
                codes[code] = (tok[1:], int(cp[tok[1:]]))
                code += 1
        out[f[3]] = (f[0], codes)
    return out


def _items(doc, page):
    """From the page's text trace: text-font words (split at spaces; Helvetica, and the embedded fonts with a character
    map on p. 98) and Type3 glyphs (as references, by raw code);
    plus image placements. Each with its position."""
    t3 = _type3_maps(doc, page)
    out = []
    for sp in page.get_texttrace():
        chars = sp["chars"]
        if sp["font"] not in t3:                   # real text: Helvetica in the tables; p. 98's embedded fonts
            word = []
            for c in list(chars) + [(32, 0, None, None)]:
                if c[0] == 32 or c[3] is None:
                    if word:
                        x0, y0 = min(w[3][0] for w in word), min(w[3][1] for w in word)
                        x1, y1 = max(w[3][2] for w in word), max(w[3][3] for w in word)
                        out.append({"k": "t", "x": x0, "x1": x1, "y": (y0 + y1) / 2, "size": sp["size"],
                                    "t": "".join(chr(w[0]) for w in word)})
                    word = []
                else:
                    word.append(c)
        elif sp["font"] in t3:
            fx, codes = t3[sp["font"]]
            for c in chars:
                g = codes.get(c[1])
                x0, y0, x1, y1 = c[3]
                out.append({"k": "g", "x": x0, "x1": x1, "y": (y0 + y1) / 2, "size": sp["size"],
                            "g": [fx, g[0] if g else None, g[1] if g else None]})
    for img in page.get_images(full=True):
        for r in page.get_image_rects(img[0]):
            out.append({"k": "i", "x": r.x0, "x1": r.x1, "y": (r.y0 + r.y1) / 2, "h": r.height, "xref": img[0]})
    return out


def _row_boxes(page):
    """The table's rows: rectangles spanning the table width."""
    return sorted({(round(it[1].y0, 1), round(it[1].y1, 1)) for d in page.get_drawings() for it in d["items"]
                   if it[0] == "re" and it[1].width > 500 and 15 < it[1].height < 400})


def _lines(items, tol=4.0):
    lines = []
    for it in sorted(items, key=lambda i: i["y"]):
        if lines and it["y"] - lines[-1][0]["y"] <= tol:
            lines[-1].append(it)
        else:
            lines.append([it])
    return [sorted(l, key=lambda i: i["x"]) for l in lines]


def parse_table(doc, pages):
    rows = []
    for pno in pages:
        page = doc[pno - 1]
        its = _items(doc, page)
        boxes = _row_boxes(page)
        anchors = sorted((it["y"], int(it["t"])) for it in its if it["k"] == "t" and it["x"] < 80 and it["t"].isdigit())
        for i, (y, serial) in enumerate(anchors):
            box = [b for b in boxes if b[0] <= y < b[1]]
            if box:
                lo, hi = min(box, key=lambda b: b[1] - b[0])
            else:
                lo = (anchors[i - 1][0] + y) / 2 if i else y - 30
                hi = (anchors[i + 1][0] + y) / 2 if i + 1 < len(anchors) else y + 30
            row = [it for it in its if lo <= it["y"] < hi]
            txt = lambda a, b, f=lambda it: True: [it for it in row if it["k"] == "t" and a <= it["x"] < b and f(it)]
            strokes = [int(it["t"]) for it in txt(115, 160) if it["t"].isdigit()]
            comp_code = [it["t"] for it in txt(85, 120, lambda it: re.fullmatch(r"[01]{4}", it["t"]))]
            comp_img = [it["xref"] for it in row if it["k"] == "i" and 85 <= it["x"] < 125]
            # examples: UCS code spans, a "*" just right of a code, and the 0/1 code beneath it (same column)
            # UCS codes vs the 0/1 codes beneath them: a CJK code point is never four 0/1 digits
            codes = sorted(txt(165, 370, lambda it: re.fullmatch(r"[0-9A-F]{4,5}\*?", it["t"]) and not re.fullmatch(r"[01]{4}", it["t"])),
                           key=lambda i: (i["y"], i["x"]))
            stars = txt(165, 370, lambda it: it["t"] == "*")
            bits = txt(165, 370, lambda it: re.fullmatch(r"[01]{4}", it["t"]))
            ex_imgs = [it for it in row if it["k"] == "i" and 165 <= it["x"] < 370]
            examples = []
            for c in codes:
                star = c["t"].endswith("*") or any(abs(s["y"] - c["y"]) < 3 and 0 <= s["x"] - c["x1"] < 4 for s in stars)
                below = [b for b in bits if 0 < b["y"] - c["y"] < 14 and abs(b["x"] - c["x"]) < 6]
                img = [m["xref"] for m in ex_imgs if m["y"] < c["y"] and abs(m["x"] - c["x"]) < 8]
                examples.append({"ucs": c["t"].rstrip("*"), "star": star, "code": below[0]["t"] if below else None, "img": img[:1]})
            gb = [int(it["t"]) for it in txt(530, 600) if it["t"].isdigit()]
            # notes and the "……" after the examples: Type3 glyph references in reading order
            # notes in reading order: Type3 glyphs, and the two inline pictures (as [None, "image", xref])
            notes = [[g["g"] if g["k"] == "g" else [None, "image", g["xref"]] for g in line]
                     for line in _lines([it for it in row if it["k"] in ("g", "i") and 360 <= it["x"] < 535])]
            # Type3 glyphs in the examples column (the notes column starts at x ≈ 361: 370 took their first glyphs)
            more = [g["g"] for g in row if g["k"] == "g" and 165 <= g["x"] < 360]
            # pictures in the examples column that no example claims: the "……" (a picture of "…", drawn twice)
            claimed = {x for e in examples for x in e["img"]}
            more_imgs = [m["xref"] for m in sorted(ex_imgs, key=lambda m: m["x"]) if m["xref"] not in claimed]
            rows.append({"page": pno, "serial": serial, "strokes": strokes[0] if strokes else None,
                         "comp_code": comp_code[0] if comp_code else None, "comp_img": comp_img,
                         "examples": examples, "examples_more": more, "examples_more_imgs": more_imgs, "gb": gb, "notes_glyphs": notes})
    return rows


def decode_hex(rows):
    """Which note glyphs are "(", ")" and the hex characters 0-9 A-F, from the text layer alone: codes in the notes
    stand in brackets, so the bracket glyphs are the pair most often five glyphs apart; the four glyphs between them,
    where they fit exactly one of the row's example codes (Helvetica text), vote for their characters.
    -> {CharProc xref: character}; a glyph is decoded only when its votes are clear."""
    import collections
    seqs = [[g[2] for l in r["notes_glyphs"] for g in l if g[1] != "image"] for r in rows]
    pairs = collections.Counter((q[i], q[i + 5]) for q in seqs for i in range(len(q) - 5))
    (op, cl), _ = pairs.most_common(1)[0]
    votes = collections.defaultdict(collections.Counter)
    for r, q in zip(rows, seqs):
        codes = [e["ucs"] for e in r["examples"] if len(e["ucs"]) == 4]
        for i in range(len(q) - 5):
            if q[i] != op or q[i + 5] != cl:
                continue
            w = q[i + 1:i + 5]
            fits = [c for c in codes if len(set(w)) == len(set(c))
                    and all(dict(zip(w, c))[x] == y for x, y in zip(w, c))]
            if len(fits) == 1:
                for x, y in zip(w, fits[0]):
                    votes[x][y] += 1
    out = {op: "(", cl: ")"}
    for x, v in votes.items():
        (ch, n), *rest = v.most_common(2)
        if n >= 5 and (not rest or n >= 2 * rest[0][1]):
            out[x] = ch
    return out


def note_text(row, known):
    """The notes as text where glyphs are decoded; an undecoded glyph as ⟨CharProc xref⟩."""
    return ["".join(f"⟦image {g[2]}⟧" if g[1] == "image" else known.get(g[2], f"⟨{g[2]}⟩") for g in line)
            for line in row["notes_glyphs"]]


def bitmap_hash(doc, xref):
    """A Type3 glyph's identity: the hash of its bitmap data (the same glyph has different objects in each table)."""
    import hashlib
    st = doc.xref_stream(xref)
    return hashlib.sha1(st[st.find(b"ID\n"):]).hexdigest()


def page_text(doc, page, gmap, y_max=None):
    """A page's text in reading order: lines by position; within a line, items left to right. Type3 glyphs decode
    through gmap (bitmap hash -> character), else ⟨xref⟩; Helvetica words stay as text; images as ⟦image xref⟧.
    A gap wider than half the font size between items becomes a space."""
    items = [it for it in _items(doc, page) if y_max is None or it["y"] < y_max]
    lines = []
    for line in _lines(items, tol=max(3.0, 0.4 * min((it.get("size") or 10) for it in items) if items else 3.0)):
        out, prev = [], None
        for it in line:
            if prev is not None and it["x"] - prev["x1"] > 0.5 * (it.get("size") or prev.get("size") or 10):
                out.append(" ")
            if it["k"] == "t":
                out.append(it["t"])
            elif it["k"] == "g":
                g = gmap.get(bitmap_hash(doc, it["g"][2])) if it["g"][2] else None
                out.append(g["char"] if g else f"⟨{it['g'][2]}⟩")
            else:
                out.append(f"⟦image {it['xref']}⟧")
            prev = it
        lines.append("".join(out).rstrip())
    return [l for l in lines if l]


def run():
    import pymupdf
    doc = pymupdf.open(str(PDF))
    out = {name: parse_table(doc, pages) for name, pages in TABLES.items()}
    decoded = {}
    for name, rows in out.items():
        known = decode_hex(rows)
        decoded[name] = {str(k): v for k, v in known.items()}
        if GLYPHS.exists():                     # the full glyph map (see NOTES.md): adds the Chinese and the punctuation
            gmap = json.load(open(GLYPHS, encoding="utf-8"))
            for x in {g[2] for r in rows for l in r["notes_glyphs"] for g in l if g[1] != "image"}:
                if x not in known and bitmap_hash(doc, x) in gmap:
                    known[x] = gmap[bitmap_hash(doc, x)]["char"]
        for r in rows:
            r["notes"] = note_text(r, known)
    out["decoded_glyphs"] = decoded
    # the prose pages, and each table's title and column headers (above its first row), as text
    gmap = json.load(open(GLYPHS, encoding="utf-8")) if GLYPHS.exists() else {}
    out["pages"] = {str(p): page_text(doc, doc[p - 1], gmap) for p in PROSE}
    for name, pages in TABLES.items():
        first = doc[pages[0] - 1]
        top = min((b[0] for b in _row_boxes(first)), default=None)
        out[f"{name}_header"] = page_text(doc, first, gmap, y_max=top)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    for name in TABLES:
        rows = out[name]
        print(name, len(rows), "rows;", sum(len(r["examples"]) for r in rows), "examples;",
              len(out["decoded_glyphs"][name]), "note glyphs decoded:", "".join(sorted(out["decoded_glyphs"][name].values())))


if __name__ == "__main__":
    run()
