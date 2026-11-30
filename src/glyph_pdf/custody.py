"""Chain of custody for the 2002 guide's conversion:

    0  glyph.pdf                              the original (Acrobat Distiller 5.0.5, 2002; p. 98 added 2005)
    1  build/glyph-2002-accessible.pdf      the same pages, text as real text in the fonts it was printed in
    2  build/glyph-2002-modern-fonts.pdf    1 with the current DynaFont releases, in place
    3  build/glyph-2026.pdf                 the same data as a structured document (new layout)

For every link it records what changed, the evidence that nothing else did, and the SHA-256 of every input, tool
and output, in build/custody/custody.json and CHAIN_OF_CUSTODY.md. It only reads: build the outputs
first (python -m glyph_pdf.typeset; python -m glyph_pdf.restructure).

    python -m glyph_pdf.custody
"""

from __future__ import annotations

import collections
import datetime
import hashlib
import json
import re
import subprocess

from .extract import PDF, GLYPHS, OUT as TABLES
from .paths import ROOT, BUILD

R = ROOT
T2 = BUILD
OUTS = {"1": T2 / "glyph-2002-accessible.pdf", "2": T2 / "glyph-2002-modern-fonts.pdf", "3": T2 / "glyph-2026.pdf"}
DIR = T2 / "custody"
SCANS = [7, 8, 9, 10, 11, 12, 53, 54, 55, 56, 57, 58]
PICTURE_AS_TEXT = {(14, 419): "港"}          # (page, xref) replaced by text in stage 1 (typst2002.IMAGE_TEXT)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(p):
    return str(p.relative_to(R)) if str(p).startswith(str(R)) else str(p)


def strip(t):
    return re.sub(r"[\s⁠]", "", t)


# ------------------------------------------------------------------------------------------------------- provenance
def provenance(stages=("1", "2", "3")):
    """Inputs as locked (inputs.lock.json: name, source, SHA-256 - verified now), derived files, tools, outputs."""
    from . import inputs
    lock = inputs.load()
    status = inputs.verify(missing_ok=True)
    tools = sorted((R / "src" / "glyph_pdf").glob("*.py")) + sorted((R / "scripts").glob("*")) + [R / "inputs.lock.json"]
    derived = [GLYPHS, TABLES] + sorted((T2 / "fonts").glob("*.ttf"))
    typst = subprocess.run(["typst", "--version"], capture_output=True, text=True).stdout.strip()
    git = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=R).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", "src", "scripts", "decisions", "inputs.lock.json"],
                           capture_output=True, text=True, cwd=R).stdout.strip()
    return {"inputs (inputs.lock.json)": {k: {"sha256": v["sha256"], "source": v["source"], "check": status[k]}
                                          for k, v in lock.items()},
            "derived (built here; glyph2002_glyphs.json holds reviewed decisions and is in the repository)":
                {rel(p): sha(p) for p in derived},
            "code": {"git commit": git or None, "uncommitted changes": bool(dirty),
                     "files": {rel(p): sha(p) for p in tools if p.is_file()}},
            "typst": typst,
            "outputs": {k: {"file": rel(p), "sha256": sha(p)} for k, p in OUTS.items() if k in stages}}


# --------------------------------------------------------------------------------------------------------- stage 0→1
def decode_evidence():
    """How every glyph of the original's bitmap text was read."""
    g = json.loads(GLYPHS.read_text(encoding="utf-8"))
    fam = collections.Counter(v["source"].split(" ")[0] for v in g.values())
    ious = sorted(float(m.group(1)) for v in g.values() if (m := re.search(r"IoU ([\d.]+)", v["source"])))
    low = [v for v in g.values() if "low confidence" in v["source"]]
    corrected = [{"char": v["char"], "evidence": v["source"].split("; ")[-1]} for v in g.values() if "corrected" in v["source"]]
    return {"glyph bitmaps": len(g), "matched in": dict(fam), "IoU median": ious[len(ious) // 2], "IoU min": ious[0],
            "IoU >= 0.9": sum(i >= 0.9 for i in ious), "low confidence (bold headings, read in context)": len(low),
            "corrections": corrected}


def forward_render():
    """Every Type3 glyph bitmap of the original against its decoded character rendered from a font at the bitmap's own
    raster size (FreeType, the font's own instructions; bold headings with the outputs' 2 % / 2.2 % em emboldening),
    pixel IoU of the ink, centred, at the best shift within ±3 px: the original font file, the copy embedded in stage 1 (baked outlines,
    no instructions), and stage 2's DynaFont release."""
    import ctypes
    import freetype
    import numpy as np
    import pymupdf
    from . import typeset as T
    from .extract import bitmap_hash
    doc = pymupdf.open(PDF)
    gmap = json.loads(GLYPHS.read_text(encoding="utf-8"))
    T.FONT_FILES.clear(); T.FONT_FILES.update(T.FILES_PERIOD)
    fam_of = {}
    for fx, (fam, _) in T.classify_type3(doc, gmap).items():
        cp = int(re.search(r"/CharProcs\s+(\d+) 0 R", doc.xref_object(fx)).group(1))
        for x in {int(v) for v in re.findall(r"\s(\d+) 0 R", doc.xref_object(cp))}:
            fam_of.setdefault(bitmap_hash(doc, x), (fam, x))
    files = {"original font": {"ming": (T.FILES_PERIOD["ming"][0], 0), "kai": (T.FILES_PERIOD["kai"][0], 0),
                               "tnr": (T.FILES_PERIOD["tnr"][0], 0)},
             "stage 1 (embedded, baked)": {"ming": (T2 / "fonts" / "MingLiU.ttf", 0), "kai": (T2 / "fonts" / "DFKai-SB.ttf", 0),
                                           "tnr": (T.FILES_PERIOD["tnr"][0], 0)},
             "stage 2 (modern)": {"ming": (T.FILES_MODERN["ming"][0], 0), "kai": (T.FILES_MODERN["kai"][0], 0),
                                  "tnr": (T.FILES_PERIOD["tnr"][0], 0)}}
    emb = {"original font": 0.02, "stage 1 (embedded, baked)": 0.02, "stage 2 (modern)": 0.022}
    faces = {}

    def bitmap(x):
        st = doc.xref_stream(x)
        a, _, _, d, e, f = map(float, re.search(rb"([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+cm", st).groups())
        w, h = map(int, re.search(rb"/W (\d+)\s*/H (\d+)", st).groups())
        data = st[st.find(b"ID\n") + 3:]; rowb = (w + 7) // 8
        return np.unpackbits(np.frombuffer(data[:rowb * h], np.uint8).reshape(h, rowb), axis=1)[:, :w] == 0

    def render(path, ch, ppem, bold):
        face = faces.get(path) or faces.setdefault(path, freetype.Face(str(path), 0))
        face.set_pixel_sizes(0, ppem)
        gi = face.get_char_index(ord(ch))
        if not gi:
            return None
        face.load_glyph(gi, freetype.FT_LOAD_NO_BITMAP)
        if bold:
            freetype.raw.FT_Outline_Embolden(ctypes.byref(face.glyph._FT_GlyphSlot.contents.outline), int(bold * ppem * 64))
        face.glyph.render(freetype.FT_RENDER_MODE_NORMAL)     # as the decoder rendered: grey, threshold at half
        b = face.glyph.bitmap
        if not b.rows:
            return None
        return np.array(b.buffer, np.uint8).reshape(b.rows, b.pitch)[:, :b.width] > 127

    def ink(m):                      # crop to the ink: tricky fonts' bitmaps also span their zero-area reference points
        ys, xs = np.nonzero(m)
        return m[ys.min():ys.max() + 1, xs.min():xs.max() + 1] if len(ys) else m

    def iou(q, g):
        q, g = ink(q), ink(g)
        H, W = q.shape[0] + g.shape[0] + 8, q.shape[1] + g.shape[1] + 8
        A = np.zeros((H, W), np.float32); A[4:4 + q.shape[0], 4:4 + q.shape[1]] = q
        best = 0.0
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                B = np.zeros((H, W), bool)
                y0, x0 = 4 + dy + (q.shape[0] - g.shape[0]) // 2, 4 + dx + (q.shape[1] - g.shape[1]) // 2
                if y0 < 0 or x0 < 0:
                    continue
                B[y0:y0 + g.shape[0], x0:x0 + g.shape[1]] = g
                i = (B & (A > 0)).sum()
                best = max(best, i / ((A > 0).sum() + B.sum() - i))
        return best
    out = {}
    for name, fonts in files.items():
        scores, exact = collections.defaultdict(list), collections.Counter()
        for k, v in gmap.items():
            m = re.search(r"at (\d+) px/em", v["source"])
            if not m or k not in fam_of or not v["char"].strip():
                continue
            fam, x = fam_of[k]
            base = fam.rstrip("b")
            if base not in fonts:
                continue
            g = render(fonts[base][0], v["char"], int(m.group(1)), emb[name] if fam.endswith("b") and base != "tnr" else 0)
            if g is None:
                continue
            sc = iou(bitmap(x), g)
            scores[fam].append(float(sc)); exact[fam] += int(sc >= 0.999)
        out[name] = {fam: {"glyphs": len(v), "IoU median": round(float(np.median(v)), 4), "IoU min": round(float(min(v)), 4),
                           "pixel-identical": exact[fam]} for fam, v in sorted(scores.items())}
    return out


def geometry(a, b):
    diffs = [i + 1 for i in range(max(len(a), len(b))) if i >= len(a) or i >= len(b)
             or abs(a[i].rect.width - b[i].rect.width) > 0.01 or abs(a[i].rect.height - b[i].rect.height) > 0.01]
    return {"pages": [len(a), len(b)], "pages with different size": diffs}


def pixels(a, b, dpi=150):
    """Ink of the original missing from the rebuild / extra in it (1 px tolerance), per page."""
    import numpy as np
    import pymupdf

    def ink(page):
        pm = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.stride)[:, :pm.width] < 128

    def dil(m):
        n = m.copy(); n[1:] |= m[:-1]; n[:-1] |= m[1:]; o = n.copy(); o[:, 1:] |= n[:, :-1]; o[:, :-1] |= n[:, 1:]
        return o
    rows = []
    for i in range(len(a)):
        x, y = ink(a[i]), ink(b[i])
        h, w = min(x.shape[0], y.shape[0]), min(x.shape[1], y.shape[1])
        x, y = x[:h, :w], y[:h, :w]
        rows.append((i + 1, round(float((x & ~dil(y)).sum() / max(x.sum(), 1)), 4),
                     round(float((y & ~dil(x)).sum() / max(y.sum(), 1)), 4)))
    groups = {"prose": [1, 2, 3, 4, 5, 6, 13, 52, 59], "tables": list(range(14, 52)) + list(range(60, 98)), "p98": [98],
              "replaced scans (vs the scan)": SCANS}
    summary = {k: {"missing max": max(r[1] for r in rows if r[0] in v), "extra max": max(r[2] for r in rows if r[0] in v),
                   "missing mean": round(sum(r[1] for r in rows if r[0] in v) / len(v), 4),
                   "extra mean": round(sum(r[2] for r in rows if r[0] in v) / len(v), 4)} for k, v in groups.items()}
    return {"per page [page, missing, extra]": rows, "summary": summary}


def mask_pixels(doc, xref, flip=False, invert=False):
    """A picture's pixels as the reader saw them: stencil masks as their paint mask (0/255), flipped upright."""
    import pymupdf
    pm = pymupdf.Pixmap(doc, xref)
    if pm.alpha and pm.n == 1:            # a stencil mask: alpha only
        data = bytes(pm.samples)
    else:
        if pm.colorspace and pm.colorspace.n not in (1, 3):
            pm = pymupdf.Pixmap(pymupdf.csRGB, pm)
        if pm.alpha:
            pm = pymupdf.Pixmap(pm, 0)
        data = bytes(pm.samples)
    stride = len(data) // pm.height
    rows = [data[i * stride:(i + 1) * stride] for i in range(pm.height)]
    data = b"".join(reversed(rows)) if flip else b"".join(rows)
    if invert:
        data = data.translate(bytes(range(255, -1, -1)))
    return pm.width, pm.height, data


def rebuilt_alpha(doc, xref, smask):
    """A rebuilt picture's coverage: its soft mask (Typst writes PNG alpha as an SMask), else its pixels."""
    import pymupdf
    if smask:
        pm = pymupdf.Pixmap(doc, smask)
        return pm.width, pm.height, bytes(pm.samples)
    pm = pymupdf.Pixmap(doc, xref)
    if pm.colorspace and pm.colorspace.n not in (1, 3):
        pm = pymupdf.Pixmap(pymupdf.csRGB, pm)
    return pm.width, pm.height, bytes(pm.samples)


def placements(page):
    """A page's picture placements in drawing order: (xref, bbox, transform). The xref is read from the content
    stream's Do operators (resolved through the page's resources), not from PyMuPDF's image identification, which
    matches by digest and gives one xref for different pictures in Typst's output."""
    from .typeset import _TOK
    names = {x[7]: x[0] for x in page.get_images(full=True)}
    toks = _TOK.findall(page.read_contents())
    dos = [names[toks[i - 1].decode("latin1")[1:]] for i, t in enumerate(toks)
           if t == b"Do" and toks[i - 1].decode("latin1")[1:] in names]
    info = page.get_image_info(xrefs=False)
    if len(info) != len(dos):
        raise ValueError(f"p. {page.number + 1}: {len(info)} placements, {len(dos)} Do")
    return [(x, i["bbox"], i["transform"]) for x, i in zip(dos, info)]


def _ink(page, dpi=150, size=None):
    import numpy as np
    import pymupdf
    m = pymupdf.Matrix(dpi / 72, dpi / 72)
    if size:                                   # render scaled to another page's box
        m = pymupdf.Matrix(size[0] / page.rect.width * dpi / 72, size[1] / page.rect.height * dpi / 72)
    pm = page.get_pixmap(matrix=m, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.stride)[:, :pm.width] < 128


def _agree(x, y):
    """Ink of x missing from y / extra in y, 1 px tolerance."""
    def dil(m):
        n = m.copy(); n[1:] |= m[:-1]; n[:-1] |= m[1:]; o = n.copy(); o[:, 1:] |= n[:, :-1]; o[:, :-1] |= n[:, 1:]
        return o
    h, w = min(x.shape[0], y.shape[0]), min(x.shape[1], y.shape[1])
    x, y = x[:h, :w], y[:h, :w]
    return (round(float((x & ~dil(y)).sum() / max(x.sum(), 1)), 4), round(float((y & ~dil(x)).sum() / max(y.sum(), 1)), 4))


def spliced(out, find=False, scans=None, decided=False):
    """The scanned pages' replacements: each output page's text = its source page's (Kai_Guide.pdf / Song_Guide.pdf),
    and it renders as the source page does (ink missing / extra, 1 px). find: locate the page in out by its text
    (glyph-2026); scans: also how the source page's ink sits on glyph.pdf's scan of it (evidence they are the page)."""
    import pymupdf
    from . import inputs
    from .typeset import SPLICE
    from . import embed
    srcs = {name: pymupdf.open(inputs.path(name)) for name, _ in SPLICE.values()}
    shown = dict(srcs) | {embed.SRC: pymupdf.open(embed.build())}     # as spliced: Song_Guide.pdf with its fonts
    texts = [strip(p.get_text()) for p in out] if find else None
    rows = {}
    for pno, (name, n) in sorted(SPLICE.items()):
        sp = srcs[name][n - 1]
        st = strip(sp.get_text())
        if decided:                                # re-set pages: the guide character decisions applied
            from .typeset import guide_char
            st = "".join(map(guide_char, st))
        k = texts.index(st) if find and st in texts else (pno - 1 if not find else None)
        row = {"source": f"{name} p. {n}", "output page": None if k is None else k + 1,
               "text identical": k is not None and strip(out[k].get_text()) == st}
        if k is not None:
            op = out[k]
            row["render vs source (missing, extra)"] = _agree(_ink(shown[name][n - 1], size=(op.rect.width, op.rect.height)), _ink(op))
        if scans is not None:
            scan = scans[pno - 1]
            sz = (scan.rect.width, scan.rect.height)
            row["source vs the scan (missing, extra)"] = _agree(_ink(scan), _ink(sp, size=sz))
            if shown[name] is not srcs[name]:
                row["fonts embedded vs the scan (missing, extra)"] = _agree(_ink(scan), _ink(shown[name][n - 1], size=sz))
        rows[pno] = row
    return rows


def pictures_0_to_1(o, a):
    """Every picture placement of the original against the rebuild's, in drawing order: same box (±0.05 pt) and the
    same pixels (masks: the paint mask, turned upright where the original drew it upside down). The scanned pages are
    replaced by their sources and checked by spliced()."""
    from .typeset import SPLICE
    out = {"placements": 0, "same box": 0, "same pixels": 0, "replaced by text": [], "pages replaced by their source": [],
           "problems": []}
    for i in range(len(o)):
        po, pa = o[i], a[i]
        if i + 1 in SPLICE:                      # a scan, replaced by its born-digital source page (see spliced)
            out["pages replaced by their source"].append(i + 1)
            continue
        io = [{"xref": x, "bbox": b, "transform": t} for x, b, t in placements(po)]
        ia = [{"xref": x, "bbox": b, "transform": t} for x, b, t in placements(pa)]
        smask = {x[0]: x[1] for x in pa.get_images(full=True)}
        io_kept = []
        for x in io:
            if (i + 1, x["xref"]) in PICTURE_AS_TEXT:
                out["replaced by text"].append({"page": i + 1, "xref": x["xref"], "now": PICTURE_AS_TEXT[(i + 1, x["xref"])]})
            else:
                io_kept.append(x)
        if len(io_kept) != len(ia):
            out["problems"].append({"page": i + 1, "original": len(io_kept), "rebuild": len(ia)}); continue
        for x, y in zip(io_kept, ia):
            out["placements"] += 1
            if all(abs(p - q) < 0.05 for p, q in zip(x["bbox"], y["bbox"])):
                out["same box"] += 1
            else:
                out["problems"].append({"page": i + 1, "xref": x["xref"], "box": [x["bbox"], y["bbox"]]})
            raw_o = o.xref_stream_raw(x["xref"])
            if "/DCTDecode" in o.xref_object(x["xref"]) and raw_o == a.xref_stream_raw(y["xref"]):
                out["same pixels"] += 1; continue
            w, h, po_px = mask_pixels(o, x["xref"], flip=x["transform"][3] < 0)
            w2, h2, pa_px = rebuilt_alpha(a, y["xref"], smask.get(y["xref"]))
            if (w, h) == (w2, h2) and (po_px == pa_px or po_px == pa_px.translate(bytes(range(255, -1, -1)))
                                       or _gray_equal(po_px, pa_px, w * h)):
                out["same pixels"] += 1
            else:
                out["problems"].append({"page": i + 1, "xref": x["xref"], "pixels": [w, h, w2, h2]})
    return out


def _gray_equal(a, b, n):
    """An original picture with colour vs the rebuild's (RGB) - equal when one is the other's channel expansion."""
    if len(a) == n and len(b) == 3 * n:
        return a == bytes(b[0::3])
    if len(b) == n and len(a) == 3 * n:
        return b == bytes(a[0::3])
    return False


def text_equal(a, b, decided=()):
    """Per page, the extracted text without whitespace and word joiners; on the pages in decided, a's text with the
    guide character decisions applied first (decisions/guide_chars.json), each application counted."""
    from .typeset import guide_char
    diff, applied = [], collections.Counter()
    for i in range(len(a)):
        ta = strip(a[i].get_text())
        if i + 1 in decided:
            applied.update(ch for ch in ta if guide_char(ch) != ch)
            ta = "".join(map(guide_char, ta))
        if ta != strip(b[i].get_text()):
            diff.append(i + 1)
    return {"pages compared": len(a), "pages with different text": diff,
            "guide character decisions applied": {f"{k} → {guide_char(k)}": v for k, v in applied.items()}}


TYPST_FALLBACK = ("LibertinusSerif", "NewCM", "NewComputerModern", "DejaVuSansMono")   # fonts bundled in Typst


def locked_fonts():
    """PostScript name (and full name) of every face of every font file in inputs.lock.json -> "input[face]"."""
    from fontTools.ttLib import TTCollection, TTFont
    from . import inputs
    out = {}
    for k in inputs.load():
        p = inputs.path(k)
        if p.suffix.lower() not in (".ttf", ".ttc", ".otf") or not p.exists():
            continue
        faces = TTCollection(p, lazy=True).fonts if p.suffix.lower() == ".ttc" else [TTFont(p, lazy=True)]
        for i, t in enumerate(faces):
            for nid in (6, 4):
                n = t["name"].getDebugName(nid)
                if n:
                    out.setdefault(n, f"{k}[{i}]" if len(faces) > 1 else k)
    return out


def fonts_drawing(doc, locked=None):
    """Every font that puts ink on a page of doc (whitespace and joiners aside): pages, characters, and whether it is
    one of Typst's bundled fonts - its fallback when none of the fonts asked for has the glyph."""
    out = {}
    for p in doc:
        for sp in p.get_texttrace():
            if sp["type"] in (1, 3):                 # the stroke pass of fake bold; invisible text
                continue
            ink = [chr(c[0]) for c in sp["chars"] if chr(c[0]).strip() and c[0] != 0x2060]
            if not ink:
                continue
            name = re.sub(r"^[A-Z]{6}\+", "", sp["font"])
            e = out.setdefault(name, {"pages": set(), "characters": 0, "distinct": set(),
                                      "Typst fallback": name.startswith(TYPST_FALLBACK)})
            e["pages"].add(p.number + 1)
            e["characters"] += len(ink)
            e["distinct"].update(ink)
    def source(name):                       # PDF font names can be cut short (Typst writes at most ~24 characters)
        return locked.get(name) or next((v for n, v in locked.items() if len(name) >= 20 and n.startswith(name)), "**not locked**")
    return {k: {**v, "pages": sorted(v["pages"]), "distinct": len(v["distinct"]),
                **({"drew": "".join(sorted(v["distinct"]))} if v["Typst fallback"] else {}),
                **({"input": source(k)} if locked is not None else {})} for k, v in out.items()}


# --------------------------------------------------------------------------------------------------------- stage 1→3
def data_in_2026(n, one=None):
    """glyph-2026.pdf against the data: every table row's fields in order, the prose as in stage 1, every picture's
    pixels, every scan."""
    import pymupdf
    content = json.loads((T2 / "modern2026" / "content.json").read_text(encoding="utf-8"))
    rows_src = json.loads(TABLES.read_text(encoding="utf-8"))
    printed = printed_numbers(content)
    def body(i, p):                              # a page's text without its page-number footer
        lines = [l for l in p.get_text().splitlines() if l.strip()]
        if lines and i + 1 in printed and lines[-1].strip() == str(printed[i + 1]):
            lines = lines[:-1]
        return strip("".join(lines))
    pages = [body(i, p) for i, p in enumerate(n)]
    res_pagination = pagination(n, content, pages, one)
    text = "".join(pages)
    res = {}
    # tables: each row's fields, in order, in the text (fields from glyph2002.json; notes as decoded for stage 1)
    for key in ("kai", "song"):
        pos, missing = 0, []
        for src, row in zip(rows_src[key], content[key]):
            assert src["serial"] == row["serial"]
            toks = [str(src["serial"]), src["comp_code"] or "", str(src["strokes"])]
            for e in src["examples"]:
                toks += [e["ucs"] + ("*" if e["star"] else ""), e["code"] or ""]
            toks += ["…" * len(src.get("examples_more_imgs", []))]
            toks += [strip(t) for k, t in row["notes"] if k == "text"]
            toks += [str(g) for g in src["gb"]]
            for t in filter(None, toks):
                j = text.find(t, pos)
                if j < 0:
                    missing.append({"serial": src["serial"], "field": t}); continue
                pos = j + len(t)
        res[f"{key} table"] = {"rows": len(rows_src[key]), "fields missing or out of order": missing[:20],
                               "count missing": len(missing)}
    ap = content["appendix"]
    pos, missing = 0, []
    for row in ap["rows"]:
        toks = [str(row["serial"]), row["component"]["code"] or "", str(row["strokes"])]
        for e in row["examples"]:
            toks += [e["char"], e["ucs"] + ("*" if e["star"] else ""), e["code"] or ""]
        toks += [row["more"]] + [strip(t) for k, t in row["notes"] if k == "text"] + [str(g) for g in row["gb"]]
        for t in filter(None, toks):
            j = text.find(t, pos)
            if j < 0:
                missing.append({"serial": row["serial"], "field": t}); continue
            pos = j + len(t)
    res["appendix table"] = {"rows": len(ap["rows"]), "fields missing or out of order": missing, "count missing": len(missing)}
    # prose: the paragraphs' characters equal stage 1's (pp. 3-5), restored spaces aside (stage 1 built in this run)
    prose = "".join(strip(b[1] if b[0] in ("h1", "h2") else (b[1] or "") + b[2]) for b in content["prose"] if b[0] != "page")
    res["prose (序言, 鳴謝) = stage 1 pp. 3-5"] = None if one is None else \
        _seq_report(strip("".join(one[i].get_text() for i in (2, 3, 4))), prose)
    res["prose present in glyph-2026.pdf"] = all(strip(b[-1]) in text for b in content["prose"] if b[0] != "page")
    for k in ("cover", "contents"):
        res[f"{k} lines present"] = all(strip(t) in text for t in content[k])
    res["appendix intro/notes present"] = all(strip(t) in text for t in [ap["intro"]] + ap["tail"])
    # pictures: every picture file the content names is in the PDF, pixel for pixel; each file is the original's
    files = sorted({p for key in ("kai", "song") for r in content[key]
                    for p in [r["component"]["img"]] + [e["img"] for e in r["examples"]] + [t for k, t in r["notes"] if k == "img"] if p}
                   | {r["component"]["img"] for r in ap["rows"] if r["component"]["img"]}
                   | {v for g in content["guides"].values() for it in g["items"] for p in it.get("paras", []) for k, v, _ in p if k == "img"})
    in_pdf = set()
    for page in n:
        for x in page.get_images(full=True):
            w, h, px = rebuilt_alpha(n, x[0], x[1])
            in_pdf.add(hashlib.sha256(px).hexdigest())
    absent = []
    for f in files:
        pm = pymupdf.Pixmap(str(T2 / f[1:]))
        px = bytes(pm.samples[pm.n - 1::pm.n]) if pm.alpha else bytes(pm.samples)
        if hashlib.sha256(px).hexdigest() not in in_pdf:
            absent.append(f)
    res["pictures"] = {"distinct picture files": len(files), "not found pixel-identical in the PDF": absent}
    # the guides: from their born-digital sources, every item's label, paragraphs and footnotes in order
    for key, g in content["guides"].items():
        pos, missing, total = 0, [], 0
        plain = lambda segs: strip("".join(v for k, v, _ in segs if k == "t"))
        toks = [strip("".join(plain(t) for t in g["title"]))]
        notes_of = lambda pg: [x for nt in g["notes"] if nt.get("page", pg) == pg for x in (nt["label"], plain(nt["segs"]))]
        page = 1                                  # in page order: a page's items, then its footnotes at its foot
        for it in g["items"]:
            if "page" in it:
                toks += notes_of(page)
                page = it["page"]
                continue
            toks += [it["label"]] + [plain(p) for p in it["paras"]]
        toks += notes_of(page)
        for t in filter(None, toks):
            total += 1
            j = text.find(t, pos)
            if j < 0:
                missing.append(t[:40]); continue
            pos = j + len(t)
        pics = [v for it in g["items"] for p in it.get("paras", []) for k, v, _ in p if k == "img"]
        res[f"{key} (from its born-digital source)"] = {"items": sum(1 for it in g["items"] if "page" not in it and not it.get("cont")),
                                                       "footnotes": len(g["notes"]),
                                                       "pictures": len(pics), "fields": total,
                                                       "missing or out of order": missing, "count missing": len(missing)}
    from .restructure import PICTURE_CHARS
    res["pictures set as characters (decisions/guide_pictures.json)"] = {h[:16]: v["char"] + " — " + v["where"] for h, v in PICTURE_CHARS.items()}
    res["pagination"] = res_pagination
    res["space decisions"] = collections.Counter(f'{d["between"]} ({d["rule"]})' for d in content["space_decisions"])
    return res


def printed_numbers(content):
    """The page number the original prints on each page: its guides and tables are numbered from 1 each (glyph.pdf's
    pp. 7-12, 14-51, 53-58, 60-97), its other pages not at all."""
    from .typeset import GUIDES
    sections = [list(GUIDES["Kai_Guide.pdf"]), sorted({r["page"] for r in content["kai"]}),
                list(GUIDES["Song_Guide.pdf"]), sorted({r["page"] for r in content["song"]})]
    return {p: i + 1 for sec in sections for i, p in enumerate(sec)}


def pagination(n, content, pages, one=None):
    """glyph-2026's pages against the original's: as many pages; on every page, each piece of content the content
    model takes from that original page (prose by its page breaks, the guides by their sources' pages, table rows by
    their page) found on the same page here, in order; the page numbers printed as the original prints them."""
    import pymupdf
    from .restructure import GUIDE_PAGES, PARTS, plain
    from .typeset import GUIDES
    expect = collections.defaultdict(list)
    expect[1] += [strip(t) for t in content["cover"]]
    expect[2].append(strip(content["contents"][0]))
    pg = 3
    for b in content["prose"]:
        if b[0] == "page":
            pg = b[1]
            continue
        expect[pg].append(strip(b[1] if b[0] in ("h1", "h2") else b[2]))
    for p, key in PARTS.items():
        expect[p].append(strip(content["parts"][key][0]))
    for key, f in GUIDE_PAGES.items():
        first, g = GUIDES[f][0], content["guides"][key]
        pg = first
        expect[first] += [strip(plain(t)) for t in g["title"]]
        for it in g["items"]:
            if "page" in it:
                pg = first + it["page"] - 1
                continue
            expect[pg] += [it["label"]] + [strip(plain(p)) for p in it["paras"]]
        for nt in g["notes"]:
            expect[first + nt["page"] - 1] += [nt["label"], strip(plain(nt["segs"]))]
    for key in ("kai", "song"):
        for r in content[key]:
            expect[r["page"]] += [str(r["serial"])] + [strip(t) for k, t in r["notes"] if k == "text"]
    expect[98] += [strip(content["appendix"]["intro"])] + [str(r["serial"]) for r in content["appendix"]["rows"]]
    off = {}
    for pno, toks in sorted(expect.items()):
        t, pos = pages[pno - 1] if pno <= len(pages) else "", 0
        for tok in filter(None, toks):
            j = t.find(tok, pos)
            if j < 0:
                off.setdefault(pno, []).append(tok[:30])
                continue
            pos = j + len(tok)
    printed = printed_numbers(content)
    wrong_numbers = []
    for i, p in enumerate(n):
        lines = [l.strip() for l in p.get_text().splitlines() if l.strip()]
        want = str(printed[i + 1]) if i + 1 in printed else None
        if (want is not None and (not lines or lines[-1] != want)) or (want is None and lines and lines[-1].isdigit()
                                                                       and i + 1 not in printed and int(lines[-1]) == i + 1):
            wrong_numbers.append(i + 1)
    # the original's own: the number at the foot of each numbered page (scanned pages: their sources' numbers), read
    # from stage 1's text (the original's is bitmaps); None when stage 1 is not built in this run
    orig_wrong = None if one is None else []
    for pno, num in (printed.items() if one is not None else []):
        p = one[pno - 1]
        foot = [w[4] for w in p.get_text("words") if w[1] > p.rect.height - 50 or (pno in SPLICE_PAGES() and w[3] < 60)]
        if str(num) not in foot:
            orig_wrong.append(pno)
    return {"pages": len(n), "original pages": len(pymupdf.open(PDF)), "pages checked": len(expect),
            "pages with content missing or out of place": {k: v[:3] for k, v in off.items()},
            "printed numbers": "guides 1-6, tables 1-38, others none",
            "pages numbered differently": wrong_numbers, "numbers not found on the original's page": orig_wrong}


def SPLICE_PAGES():
    from .typeset import SPLICE
    return SPLICE


def _seq_report(a, b):
    import difflib
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ops = [(t, a[i1:i2], b[j1:j2]) for t, i1, i2, j1, j2 in sm.get_opcodes() if t != "equal"]
    return {"characters": [len(a), len(b)], "identical": not ops, "differences": ops[:20]}


# ------------------------------------------------------------------------------------------------------------- run
def run(stages=("1", "2", "3")):
    """The record for the stages built in this run (1, 2, 3: the outputs; a link needs both its ends)."""
    import pymupdf
    DIR.mkdir(parents=True, exist_ok=True)
    stages = tuple(sorted(stages))
    o = pymupdf.open(PDF)
    one, two, three = (pymupdf.open(OUTS[k]) if k in stages else None for k in "123")
    rep = {"generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "stages": list(stages),
           "provenance": provenance(stages), "0→1": None, "1→2": None, "1→3": None}
    print("provenance done", flush=True)
    if one is not None:
        b1 = json.loads((T2 / "period" / "build_report.json").read_text(encoding="utf-8"))
        rep["0→1"] = {"geometry": geometry(o, one), "decode": decode_evidence(),
                      "fonts": b1["fonts"], "type3 fonts by family": b1["type3 fonts by family"],
                      "characters placed (vs original positions)": b1["position error (pt)"],
                      "ink-aligned glyphs": sum(b1["ink-aligned glyphs"].values()),
                      "p98 re-coded": b1["p98 re-coded"], "pictures set as text": b1["pictures set as text"],
                      "pictures": pictures_0_to_1(o, one), "pixels vs 0": pixels(o, one),
                      "forward render (font → glyph bitmap)": forward_render(),
                      "scanned pages replaced by their sources": spliced(one, scans=o),
                      "Song_Guide.pdf fonts embedded": __import__("glyph_pdf.embed", fromlist=["evidence"]).evidence()}
        print("0→1 done", flush=True)
    from .typeset import SPLICE
    if one is not None and two is not None:
        b2 = json.loads((T2 / "modern" / "build_report.json").read_text(encoding="utf-8"))
        rep["1→2"] = {"geometry": geometry(one, two), "text 1 vs 2": text_equal(one, two, decided=SPLICE),
                      "characters placed (vs original positions)": b2["position error (pt)"],
                      "pictures": pictures_0_to_1(o, two), "pixels vs 0": pixels(o, two),
                      "scanned pages replaced by their sources": spliced(two, decided=True)}
        print("1→2 done", flush=True)
    if three is not None:
        rep["1→3"] = data_in_2026(three, one)
        rep["1→3"]["pages"] = len(three)
        rep["1→3"]["bookmarks"] = [t[1] for t in three.get_toc()]
        print("1→3 done", flush=True)
    locked = locked_fonts()                # stages 2 and 3 set text in installed fonts: each must be a locked input
    rep["fonts drawing ink"] = {k: fonts_drawing(d, None if k == "1" else locked)
                                for k, d in (("1", one), ("2", two), ("3", three)) if d is not None}
    (DIR / "custody.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (DIR / "CHAIN_OF_CUSTODY.md").write_text(markdown(rep), encoding="utf-8")
    print(DIR / "CHAIN_OF_CUSTODY.md")
    return rep


def song_embed(e, ok):
    """Markdown for embed.evidence()."""
    fonts = [f"  - {k}: `{v['embedded']}`, {v['treatment']}; {v['glyphs']} glyphs for {v['codes shown']} codes"
             + (f", **no glyph for {', '.join(v['codes without a glyph'])}**" if v["codes without a glyph"] else "")
             for k, v in e["fonts"].items()]
    good = (e["Song_Guide.pdf is a byte-exact prefix"] and e["content streams unchanged"] and e["text layer unchanged"]
            and not e["wrong glyphs"] and not any(v["codes without a glyph"] for v in e["fonts"].values()))
    return ["- Song_Guide.pdf's fonts embedded (it names 華康標準宋體 and 新細明體 without embedding them, so a viewer "
            "substituted; the scan was printed with them: its Song runs fit 華康標準宋體, its 新細明體 runs fit PMingLiU). "
            f"Spliced as `{e['file']}` (`{e['sha256'][:16]}…`): Song_Guide.pdf byte for byte plus one incremental update "
            f"of {e['bytes appended (one incremental update)']} bytes; content streams unchanged, text layer unchanged. "
            f"Glyphs by {e['CMaps']}. {e['characters drawn with the font\'s glyph for them']} characters drawn, each "
            f"with the font's own glyph for it; wrong: {len(e['wrong glyphs'])}. {ok(good)}", *fonts,
            "  - Bold and italic are Word's synthetic styles (the font has no such faces), measured on the scan: bold "
            "fits 0.02 em above regular, italic fits a 19° slant (18–20° within 0.1 % IoU)."]


def markdown(r):
    p, a, b, c = r["provenance"], r["0→1"], r["1→2"], r["1→3"]
    from .typeset import GUIDE_CHARS
    ok = lambda v: "**pass**" if v else "**FAIL**"
    pix = lambda s: "\n".join(f"| {k} | {v['missing mean']:.2%} / {v['missing max']:.2%} | {v['extra mean']:.2%} / {v['extra max']:.2%} |"
                              for k, v in s["summary"].items())
    L = [f"# Chain of custody: the 2002 glyph guide\n\nGenerated {r['generated']} by `python -m glyph_pdf.custody` "
         f"from the files below; the machine-readable record is `custody.json` beside this file.\n",
         "| Stage | File | SHA-256 |\n|---|---|---|",
         f"| 0 original | `{rel(PDF)}` | `{p['inputs (inputs.lock.json)']['glyph.pdf']['sha256']}` |"]
    names = {"1": "accessible (period fonts)", "2": "modern fonts", "3": "2026 structured"}
    L += [f"| {k} {names[k]} | `{v['file']}` | `{v['sha256']}` |" for k, v in p["outputs"].items()]
    code = p["code"]
    L += [f"\nCode: git commit `{code['git commit']}`" + (" **with uncommitted changes**" if code["uncommitted changes"] else "")
          + f"; Typst: {p['typst']}. Inputs (not in the repository; name, source, SHA-256 in `inputs.lock.json`), "
          "each verified for this run:\n", "| input | SHA-256 | check |\n|---|---|---|"]
    L += [f"| {k} | `{v['sha256'][:16]}…` | {v['check']} |" for k, v in p["inputs (inputs.lock.json)"].items()]
    built = r.get("stages", ["1", "2", "3"])
    if built != ["1", "2", "3"]:
        L += [f"\nBuilt in this run: stage {', '.join(built)} only (`python -m glyph_pdf.build --only {','.join(built)}`); "
              "links to stages not built are not checked here."]
    L += [""]
    def spl(rows, scans=False):
        out = ["| page | source | text identical | render vs source (missing / extra) |" + (" source vs the scan (missing / extra) | fonts embedded vs the scan |" if scans else ""),
               "|---|---|---|---|" + ("---|---|" if scans else "")]
        pct = lambda v: f"{v[0]:.2%} / {v[1]:.2%}" if v else "—"
        for pno, v in rows.items():
            rv = v.get("render vs source (missing, extra)")
            sv = v.get("source vs the scan (missing, extra)")
            ev = v.get("fonts embedded vs the scan (missing, extra)")
            out.append(f"| {pno}{'' if v['output page'] in (None, int(pno)) else ' → ' + str(v['output page'])} | {v['source']} | {ok(v['text identical'])} | "
                       + pct(rv) + " |" + (f" {pct(sv)} | {pct(ev)} |" if scans else ""))
        return out
    fd = r["fonts drawing ink"]
    L += ["## Fonts drawing ink\n",
          "Every font that puts ink on a page of each output (whitespace aside). Outputs 1 and 2 are set in their inputs "
          "only: none of Typst's bundled fonts (Libertinus Serif, New Computer Modern, DejaVu Sans Mono) may draw, and every "
          "font is a locked input. glyph-2026 may use any font: its stacks name fallbacks after the inputs.\n",
          "| output | font | input (inputs.lock.json) | pages | characters (distinct) |\n|---|---|---|---|---|"]
    for k, fonts in fd.items():
        for name, v in sorted(fonts.items(), key=lambda kv: -kv[1]["characters"]):
            src = v.get("input") or "stage 1: its own record (baked fonts, embedded subsets, the Song_Guide embed)"
            if k == "3" and src == "**not locked**":
                src = "installed (not an input)"
            L.append(f"| {k} | {name}{' (Typst fallback: ' + v['drew'] + ')' if v['Typst fallback'] and k == '3' else ' **(Typst fallback: ' + v['drew'] + ')**' if v['Typst fallback'] else ''} | "
                     f"{src} | "
                     f"{len(v['pages'])} | {v['characters']} ({v['distinct']}) |")
    fb = {k: [n for n, v in fonts.items() if v["Typst fallback"]] for k, fonts in fd.items() if k in ("1", "2")}
    un = {k: [n for n, v in fonts.items() if v.get("input") == "**not locked**"] for k, fonts in fd.items() if k == "2"}
    L += [""]
    if fb:
        L += [f"- No fallback font draws ink in outputs 1 and 2: {ok(not any(fb.values()))}" + "".join(f"; output {k}: {', '.join(v)}" for k, v in fb.items() if v)]
    if un:
        L += [f"- Every font drawing in output 2 is a locked input: {ok(not any(un.values()))}" + "".join(f"; output {k}: {', '.join(v)}" for k, v in un.items() if v)]
    L += [""]
    if a is None:
        L += ["## 0 → 1\n", "Not built in this run.\n"]
    else:
        d, pic = a["decode"], a["pictures"]
        L += ["## 0 → 1: bitmap text to real text, same pages\n",
              "**Changed:** the Type3 bitmap glyphs (Acrobat Distiller's 600 dpi rasters of the Windows fonts) are set as "
              "text in the fonts they were rasterised from; p. 98's text keeps its own embedded fonts. The 12 scanned pages "
              "are replaced by their born-digital sources (`Kai_Guide.pdf`, `Song_Guide.pdf`, archived from "
              "glyph.iso10646hk.net; created 2002-02-20), spliced in as vector pages with their own text and fonts; Song_Guide.pdf, which names its fonts without "
              "embedding them, with those fonts embedded (DFSongStd 1.04, PMingLiU 3.21). Nothing else.\n",
              f"- Geometry: {a['geometry']['pages'][0]} pages each, sizes differ on {a['geometry']['pages with different size'] or 'no'} pages. {ok(not a['geometry']['pages with different size'])}",
              f"- Reading the glyphs: {d['glyph bitmaps']} distinct bitmaps, each matched against a font rendered at its "
              f"raster size ({', '.join(f'{k} {v}' for k, v in d['matched in'].items())}); pixel IoU median {d['IoU median']}, "
              f"{d['IoU >= 0.9']} ≥ 0.9; {d['low confidence (bold headings, read in context)']} bold-heading bitmaps read at regular "
              f"weight and checked in context. Corrections, each with its evidence (`decisions/glyph2002_glyphs.json`):",
              *[f"  - {x['char']}: {x['evidence']}" for x in d["corrections"]],
              "- Fonts: " + "; ".join(f"{k}: {v}" for k, v in a["fonts"].items()) + ". MingLiU / DFKai-SB are "
              "\"tricky\" fonts (composite glyphs placed by their TrueType instructions); their outlines are baked once "
              "through FreeType so every viewer shows what Windows showed (hashes under `baked fonts`).",
              f"- Characters placed: {a['characters placed (vs original positions)']['chars']} characters, "
              f"{a['characters placed (vs original positions)']['unmatched']} unmatched, every one within "
              f"{a['characters placed (vs original positions)']['max']} pt of its original origin "
              f"(read back from the compiled PDF). {ok(a['characters placed (vs original positions)']['unmatched'] == 0 and a['characters placed (vs original positions)']['max'] <= 0.2)}",
              f"- Deliberate offsets: {a['ink-aligned glyphs']} Latin/punctuation glyphs moved so their ink sits where the "
              "original's did (the substitute font's side bearing differs by > 4 % em).",
              f"- p. 98 example characters re-coded from the UCS code printed under each: {', '.join(a['p98 re-coded'])}.",
              f"- Pictures: {pic['placements']} placements compared in drawing order: {pic['same box']} same box, "
              f"{pic['same pixels']} same pixels; problems: {len(pic['problems'])}. {ok(not pic['problems'] and pic['same box'] == pic['same pixels'] == pic['placements'])} "
              f"Replaced by text: {', '.join(f'p. {x['page']} picture {x['xref']} → {x['now']}' for x in pic['replaced by text'])}.",
              "- Ink against the original (150 dpi, 1 px tolerance; missing / extra, mean / max per page):\n",
              "| pages | missing | extra |\n|---|---|---|", pix(a["pixels vs 0"]), "",
              "- Forward render: each of the original's glyph bitmaps against its character rendered from the font at the "
              "bitmap's raster size (pixel IoU, best shift ±3 px; bold = the outputs' emboldening):\n",
              "| font | family | glyphs | IoU median | IoU min | pixel-identical |\n|---|---|---|---|---|---|",
              *[f"| {n} | {fam} | {v['glyphs']} | {v['IoU median']} | {v['IoU min']} | {v['pixel-identical']} |"
                for n, fams in a["forward render (font → glyph bitmap)"].items() for fam, v in fams.items()], "",
              "- Scanned pages replaced by their sources: the output page's text against the source page's, its rendering "
              "against the page as spliced (Song_Guide.pdf: with its fonts embedded, below), and the source page against "
              "glyph.pdf's scan of it, as a viewer substitutes its fonts and with them embedded (the scan is a print of the "
              "source: line breaks match; ink differs by print gain, scan noise and registration):\n",
              *spl(a["scanned pages replaced by their sources"], scans=True), "",
              *song_embed(a["Song_Guide.pdf fonts embedded"], ok), ""]
    if b is None:
        L += ["## 1 → 2\n", "Not built in this run (it needs stages 1 and 2).\n"]
    else:
        L += ["## 1 → 2: the same pages in the current DynaFont releases\n",
              "**Changed:** fonts only (MingLiU → DFMingLight-B5, DFKai-SB → DFKaiShuW5-B5, p. 98's fonts → DFMingLight-B5 / "
              "DFKaiShuW5-B5 / DFHKStdSong-B5), each line re-fitted to the new metrics.\n",
              f"- Text identical to stage 1 on every page: {ok(not b['text 1 vs 2']['pages with different text'])} "
              f"(different: {b['text 1 vs 2']['pages with different text'] or 'none'}; on the re-set guide pages after the "
              "guide character decisions: " + (", ".join(f"{k} × {v}" for k, v in b["text 1 vs 2"]["guide character decisions applied"].items()) or "none") + ").",
              f"- Characters placed: every one within {b['characters placed (vs original positions)']['max']} pt of the original origin. "
              f"{ok(b['characters placed (vs original positions)']['unmatched'] == 0)}",
              f"- Pictures: {b['pictures']['same pixels']} / {b['pictures']['placements']} identical. {ok(not b['pictures']['problems'])}",
              "- Scanned pages: their born-digital sources re-set in place, fonts migrated (華康香港標準楷書 / 香港標準宋體, "
              "華康細明體, Times New Roman): the text must equal the source page's; the render difference is the font change:\n",
              *spl(b["scanned pages replaced by their sources"]), "",
              "- Ink against the original:\n", "| pages | missing | extra |\n|---|---|---|", pix(b["pixels vs 0"]), ""]
    if c is None:
        L += ["## 1 → 3\n", "Not built in this run.\n"]
    else:
        sd = c["space decisions"]
        L += ["## 1 → 3: the same data, a new layout\n",
              "**Changed:** layout and presentation only, on the original's pages: every original page is the same page here "
              "(section by section, numbered as the original numbers them), A4 margins, paragraphs at regular tracking, headings in a "
              "bold as the HK-standard faces allow (one weight each: CJK stroked 0.02 em, as the guides' sources draw their bold; Latin in Times New Roman Bold) with PDF bookmarks, the text in DFHKStdSong-B5 and the notes (inline text) in DFPHKNewStdKai-B5, and a generated contents page, the component tables as "
              "tables with a repeating header, the notes' line breaks after each sentence. Word positioned some spaces "
              "instead of typing them; restored spaces are logged in `modern2026/content.json` → `space_decisions`.\n",
              *[f"- {k}: {v['rows']} rows, fields missing or out of order: {v['count missing']}. {ok(v['count missing'] == 0)}"
                for k, v in c.items() if k.endswith("table")],
              ("- Prose (序言, 鳴謝) against stage 1: not checked (stage 1 not built in this run)."
               if c['prose (序言, 鳴謝) = stage 1 pp. 3-5'] is None else
               f"- Prose (序言, 鳴謝) character for character against stage 1, restored spaces aside: "
               f"{ok(c['prose (序言, 鳴謝) = stage 1 pp. 3-5']['identical'])} ({c['prose (序言, 鳴謝) = stage 1 pp. 3-5']['characters']} characters)."),
              f"- Every paragraph present in the PDF: {ok(c['prose present in glyph-2026.pdf'])}; cover {ok(c['cover lines present'])}; "
              f"contents {ok(c['contents lines present'])}; appendix {ok(c['appendix intro/notes present'])}.",
              f"- Pictures: {c['pictures']['distinct picture files']} distinct, each pixel-identical in the PDF: "
              f"{ok(not c['pictures']['not found pixel-identical in the PDF'])}.",
              *[f"- {k}: {v['items']} items, {v['footnotes']} footnotes, {v['pictures']} pictures; fields missing or out of order: "
                f"{v['count missing']} of {v['fields']}. {ok(v['count missing'] == 0)}" for k, v in c.items() if k.endswith("(from its born-digital source)")],
              "- Pictures standing for a character (the Kai guide's font lacks 港), set as text: "
              + "; ".join(f"`{h}` → {v}" for h, v in c["pictures set as characters (decisions/guide_pictures.json)"].items()) + ".",
              "- Spaces restored: " + ", ".join(f"{k} × {v}" for k, v in sd.items()) + ".",
              "- Guide characters set as decided (`decisions/guide_chars.json`; stages 2 and 3): "
              + "; ".join(f"{k} U+{ord(k):04X} → {v['char']} U+{ord(v['char']):04X}: {v['where']}" for k, v in GUIDE_CHARS.items()) + ".",
              f"- Pagination: {c['pagination']['pages']} pages (the original {c['pagination']['original pages']}); each of "
              f"{c['pagination']['pages checked']} pages holds its original page's content: "
              f"{ok(c['pagination']['pages'] == c['pagination']['original pages'] and not c['pagination']['pages with content missing or out of place'])}"
              + "".join(f"; p. {k}: {', '.join(v)}" for k, v in c["pagination"]["pages with content missing or out of place"].items())
              + f". Page numbers as printed ({c['pagination']['printed numbers']}): "
              f"{ok(not c['pagination']['pages numbered differently'] and not c['pagination']['numbers not found on the original\'s page'])}"
              + (" (the original's own numbers not read: stage 1 not built in this run)" if c['pagination']['numbers not found on the original\'s page'] is None else "")
              + (f" (differ: {c['pagination']['pages numbered differently']}; not on the original: {c['pagination']['numbers not found on the original\'s page']})"
                 if c['pagination']['pages numbered differently'] or c['pagination']['numbers not found on the original\'s page'] else "") + ".",
              f"- {c['pages']} pages; bookmarks: " + " / ".join(c["bookmarks"]) + "\n"]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    run()
