"""Song_Guide.pdf with its fonts embedded, for glyph-2002-accessible.pdf's splice of glyph.pdf pp. 53-58.

Song_Guide.pdf (Acrobat PDFWriter 4.0, 2002-02-20) names its fonts without embedding them: Type0 fonts
/ETenms-B5-H over Adobe-CNS1, BaseFont in Big5 bytes - 華康標準宋體 (regular, ",Bold", ",Italic") and 新細明體.
A viewer substitutes whatever it has. glyph.pdf's scan of these pages was printed with the named fonts (custody:
the scan's Song runs fit 華康標準宋體, its 新細明體 runs fit PMingLiU), so the splice embeds them:

  華康標準宋體          DFSongSd.ttf (DynaComware DFSongStd 1.04, 2002)
  華康標準宋體,Bold     the same, emboldened BOLD em - Word's synthetic bold (the scan: bold sits 0.02 em above regular)
  華康標準宋體,Italic   the same, slanted SLANT degrees - Word's synthetic italic (the scan: best fit 18-20 degrees)
  新細明體              mingliu.ttc face 1 (PMingLiU 3.21, Windows XP), baked (typeset.bake: a tricky font)

Each is a subset of the glyphs the pages show, attached to the font's descriptor as FontFile2 with a CIDToGIDMap
(CID -> glyph): code -> CID by the font's own CMap (Adobe ETenms-B5-H), CID -> Unicode by Adobe UniCNS-UTF32-H,
Unicode -> glyph by the font's cmap. Nothing else changes: the output is Song_Guide.pdf byte for byte plus one
incremental update (new font file and map streams, two keys per font) - same content streams, same text layer.
TimesNewRoman (a simple TrueType font, the page numbers and English title) stays unembedded.
"""

from __future__ import annotations

import json
import re
import shutil
from functools import cache

from . import inputs
from .paths import BUILD

SRC = "Song_Guide.pdf"
OUT = BUILD / "guides" / "Song_Guide.embedded.pdf"
REPORT = BUILD / "guides" / "Song_Guide.embedded.json"
BOLD = 0.02          # em
SLANT = 19           # degrees
SONG = "華康標準宋體".encode("big5")
PLAN = {             # BaseFont (Big5 bytes) -> (input, face, embolden em, slant degrees, hinted)
    SONG: ("DFSongSd.ttf", None, 0.0, 0, False),
    SONG + b",Bold": ("DFSongSd.ttf", None, BOLD, 0, False),
    SONG + b",Italic": ("DFSongSd.ttf", None, 0.0, SLANT, False),
    "新細明體".encode("big5"): ("mingliu.ttc", 1, 0.0, 0, True),
}


def _hex(s):
    return int(s, 16), len(s) // 2


def _cmap(name):
    """An Adobe CMap file -> {code (int, nbytes): CID}, following usecmap."""
    text = inputs.path(name).read_text(encoding="latin-1")
    out = {}
    m = re.search(r"/([\w-]+)\s+usecmap", text)
    if m:
        out.update(_cmap(m.group(1)))
    for block in re.findall(r"begincidrange(.*?)endcidrange", text, re.S):
        for lo, hi, cid in re.findall(r"<([0-9a-fA-F]+)>\s*<([0-9a-fA-F]+)>\s*(\d+)", block):
            (a, n), (b, _) = _hex(lo), _hex(hi)
            for k in range(a, b + 1):
                out[(k, n)] = int(cid) + k - a
    for block in re.findall(r"begincidchar(.*?)endcidchar", text, re.S):
        for code, cid in re.findall(r"<([0-9a-fA-F]+)>\s*(\d+)", block):
            out[_hex(code)] = int(cid)
    return out


@cache
def code_cid():
    return _cmap("ETenms-B5-H")


@cache
def cid_unicode():
    """CID -> the code points UniCNS-UTF32-H maps to it, the character first: radicals (Kangxi, CJK Radicals
    Supplement) and compatibility ideographs, which share CIDs with the ideographs (CID 2096: U+2FB9 and U+9999 香),
    after it - fonts draw them as separate glyphs."""
    def alias(u):
        return 0x2E80 <= u <= 0x2FDF or 0xF900 <= u <= 0xFAFF or 0x2F800 <= u <= 0x2FA1F
    out = {}
    for (u, _), cid in _cmap("UniCNS-UTF32-H").items():
        out.setdefault(cid, []).append(u)
    return {k: sorted(v, key=lambda u: (alias(u), u)) for k, v in out.items()}


def _strings(content):
    """(font resource name, string bytes) for every string a text-showing operator shows (Tj, TJ, ', ")."""
    i, n, ops, font, out = 0, len(content), [], None, []
    while i < n:
        c = content[i:i + 1]
        if c in b" \t\r\n\f\x00":
            i += 1
        elif c == b"%":
            while i < n and content[i:i + 1] not in b"\r\n":
                i += 1
        elif c == b"(":
            depth, buf, i = 1, bytearray(), i + 1
            while depth:
                ch = content[i]
                if ch == 0x5C:                       # backslash
                    e = content[i + 1]
                    if 0x30 <= e <= 0x37:
                        j = i + 1
                        while j < i + 4 and 0x30 <= content[j] <= 0x37:
                            j += 1
                        buf.append(int(content[i + 1:j], 8) & 0xFF)
                        i = j
                        continue
                    if e in b"\r\n":
                        i += 2 + (e == 0x0D and content[i + 2:i + 3] == b"\n")
                        continue
                    buf.append({0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}.get(e, e))
                    i += 2
                    continue
                depth += (ch == 0x28) - (ch == 0x29)
                if depth:
                    buf.append(ch)
                i += 1
            ops.append(("str", bytes(buf)))
        elif c == b"<" and content[i:i + 2] != b"<<":
            j = content.index(b">", i)
            h = re.sub(rb"\s", b"", content[i + 1:j])
            ops.append(("str", bytes.fromhex((h + b"0" * (len(h) % 2)).decode())))
            i = j + 1
        elif c in b"[]":
            ops.append(("delim", c))
            i += 1
        elif c == b"/":
            m = re.match(rb"/[^\s/\[\]()<>{}%]*", content[i:])
            ops.append(("name", m.group(0)[1:].decode("latin-1")))
            i += len(m.group(0))
        else:
            m = re.match(rb"[^\s/\[\]()<>{}%]+", content[i:])
            tok = m.group(0)
            i += len(tok)
            if re.fullmatch(rb"[+-]?(\d+\.?\d*|\.\d+)", tok):
                ops.append(("num", tok))
                continue
            op = tok.decode("latin-1")
            if op == "Tf":
                font = next(v for k, v in reversed(ops) if k == "name")
            elif op in ("Tj", "TJ", "'", '"'):
                start = max((k for k, (t, _) in enumerate(ops) if t == "delim" and _ == b"["), default=-1) \
                    if op == "TJ" else len(ops) - 1
                out += [(font, v) for t, v in ops[start:] if t == "str"]
            ops = []
    return out


def _codes(s):
    """A string -> its codes by ETenms-B5-H's code space (<00>-<80> one byte, <A140>-<FEFE> two)."""
    out, i = [], 0
    while i < len(s):
        if s[i] <= 0x80:
            out.append((s[i], 1))
            i += 1
        else:
            out.append((s[i] << 8 | s[i + 1], 2))
            i += 2
    return out


def _base_font(doc, x):
    """A font's BaseFont as bytes (here Big5), read from the object's PDF syntax (#xx escapes)."""
    m = re.search(r"/BaseFont\s*/([^\s/\[\]()<>]+)", doc.xref_object(x, compressed=True))
    return re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), m.group(1).encode("latin-1"))


def _fix_id(path):
    """The update's trailer /ID: the first element stays the original file's; MuPDF writes the second (this revision)
    from random bytes. Make it the MD5 of the file with that field zeroed, written in place (same length, no offset
    moves), so the same inputs give the same bytes."""
    import hashlib
    data = bytearray(path.read_bytes())
    m = list(re.finditer(rb"/ID\s*\[\s*<([0-9A-Fa-f]{32})>\s*<([0-9A-Fa-f]{32})>\s*\]", data))[-1]
    a, b = m.start(2), m.end(2)
    data[a:b] = b"0" * 32
    data[a:b] = hashlib.md5(data).hexdigest().upper().encode()
    path.write_bytes(bytes(data))


def build(force=False):
    """-> OUT (built when missing, stale, or force). The report (REPORT) records, per font: the file embedded, its
    treatment, the codes shown, and each code's CID / character / glyph."""
    import pymupdf
    from fontTools.ttLib import TTFont
    from .typeset import bake
    import hashlib
    import inspect
    stamp = {k: inputs.load()[k]["sha256"] for k in (SRC, "DFSongSd.ttf", "mingliu.ttc", "ETen-B5-H", "ETenms-B5-H",
                                                     "UniCNS-UTF32-H")}
    stamp["code"] = hashlib.sha256((inspect.getsource(inspect.getmodule(build)) + inspect.getsource(bake)).encode()).hexdigest()
    if not force and OUT.exists() and REPORT.exists() and json.loads(REPORT.read_text())["stamp"] == stamp:
        return OUT
    OUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(inputs.path(SRC), OUT)
    doc = pymupdf.open(OUT)
    res = {}                                       # resource name per page -> font xref
    shown = {}                                     # font xref -> set of codes
    for p in doc:
        names = {f[4]: f[0] for f in p.get_fonts(full=True)}
        for font, s in _strings(p.read_contents()):
            x = names[font]
            if doc.xref_get_key(x, "Subtype")[1] == "/Type0":
                shown.setdefault(x, set()).update(_codes(s))
        res.update(names)
    c2c, c2u = code_cid(), cid_unicode()
    report = {"stamp": stamp, "fonts": {}}
    for x, codes in sorted(shown.items()):
        base = _base_font(doc, x)
        name, face, bold, slant, hinted = PLAN[base]
        src = inputs.path(name)
        t = TTFont(src, fontNumber=face or 0, lazy=True)
        cmap, order = t.getBestCmap(), t.getGlyphOrder()
        gid_of = {}
        rows, missing = {}, []
        for code in sorted(codes):
            cid = c2c.get(code)
            u = next((u for u in c2u.get(cid, []) if u in cmap), None)
            if u is None:
                missing.append(f"{code[0]:0{code[1] * 2}X}")
                continue
            gid_of[cid] = order.index(cmap[u]) if isinstance(cmap[u], str) else cmap[u]
            rows[f"{code[0]:0{code[1] * 2}X}"] = [cid, chr(u), gid_of[cid]]
        family = f"{base.decode('big5', 'replace')} embedded"
        ttf = OUT.parent / f"Song_Guide.F{x}.ttf"
        gids = sorted(set(gid_of.values()))
        tricky = bake(src, face, gids, family, ttf, embolden=bold, slant=slant, hint=hinted)
        data = ttf.read_bytes()
        cmapbytes = bytearray(2 * (max(gid_of) + 1))
        for cid, g in gid_of.items():
            cmapbytes[2 * cid:2 * cid + 2] = g.to_bytes(2, "big")
        desc = int(re.search(r"(\d+) 0 R", doc.xref_get_key(x, "DescendantFonts")[1]).group(1))
        fd = int(doc.xref_get_key(desc, "FontDescriptor")[1].split()[0])
        ff = doc.get_new_xref()
        doc.update_object(ff, f"<</Length1 {len(data)}>>")
        doc.update_stream(ff, data)
        cg = doc.get_new_xref()
        doc.update_object(cg, "<<>>")
        doc.update_stream(cg, bytes(cmapbytes))
        doc.xref_set_key(fd, "FontFile2", f"{ff} 0 R")
        doc.xref_set_key(desc, "CIDToGIDMap", f"{cg} 0 R")
        report["fonts"][base.decode("big5")] = {
            "font xref": x, "embedded": name + (f" face {face}" if face else ""),
            "treatment": ("baked (tricky)" if tricky else "outlines as drawn") + (f", emboldened {bold} em" if bold else "")
            + (f", slanted {slant} degrees" if slant else ""),
            "glyphs": len(gids), "codes shown": len(codes), "codes without a glyph": missing, "map": rows}
    doc.saveIncr()
    doc.close()
    _fix_id(OUT)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return OUT


if __name__ == "__main__":
    print(build(force=True))
    for k, v in json.loads(REPORT.read_text())["fonts"].items():
        print(k, {a: b for a, b in v.items() if a != "map"})


def evidence():
    """The custody record for OUT: Song_Guide.pdf is a byte-exact prefix (the change is one appended update), every
    page's content stream and text layer are unchanged, each code got a glyph, and every character drawn uses the
    glyph the embedded font's own cmap gives for it (the one exception: Big5 A14B, which Adobe's tables read as
    U+22EF and the Big5 fonts encode as U+2026 - checked through the CID instead)."""
    import hashlib
    import pymupdf
    from fontTools.ttLib import TTFont
    build()
    src_b, out_b = inputs.path(SRC).read_bytes(), OUT.read_bytes()
    s, e = pymupdf.open(inputs.path(SRC)), pymupdf.open(OUT)
    rep = json.loads(REPORT.read_text(encoding="utf-8"))
    fonts = {}
    for name, f in rep["fonts"].items():
        fonts[name] = {k: f[k] for k in ("embedded", "treatment", "glyphs", "codes shown", "codes without a glyph")}
    tt = {}
    for f in rep["fonts"].values():
        file, _, face = f["embedded"].partition(" face ")
        t = TTFont(inputs.path(file), fontNumber=int(face or 0), lazy=True)
        tt[f["font xref"]] = (t.getBestCmap(), {n: i for i, n in enumerate(t.getGlyphOrder())},
                              {v[2] for v in f["map"].values()})
    right, wrong = 0, []
    for p in e:
        names = {f[3]: f[0] for f in p.get_fonts(full=True)}
        for sp in p.get_texttrace():
            x = names.get(sp["font"])
            if sp["type"] == 1 or x not in tt:
                continue
            cmap, gid, mapped = tt[x]
            for c in sp["chars"]:
                if c[0] == 32:
                    continue
                want = gid[cmap[c[0]]] if c[0] in cmap else None
                if c[1] == want or (want is None and c[1] in mapped):
                    right += 1
                else:
                    wrong.append(f"p. {p.number + 1} {chr(c[0])} glyph {c[1]} (cmap: {want})")
    return {"file": str(OUT.relative_to(BUILD.parent)), "sha256": hashlib.sha256(out_b).hexdigest(),
            "Song_Guide.pdf is a byte-exact prefix": out_b[:len(src_b)] == src_b,
            "bytes appended (one incremental update)": len(out_b) - len(src_b),
            "content streams unchanged": all(a.read_contents() == b.read_contents() for a, b in zip(s, e)),
            "text layer unchanged": all(a.get_text() == b.get_text() for a, b in zip(s, e)),
            "fonts": fonts, "characters drawn with the font's glyph for them": right, "wrong glyphs": wrong,
            "CMaps": "Adobe ETenms-B5-H (over ETen-B5-H) and UniCNS-UTF32-H, from inputs.lock.json"}
